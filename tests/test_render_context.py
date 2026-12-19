import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image, ImageChops, ImageDraw
from rdkit import Chem

from scripts.render_context import draw_reaction, render


class ContextRenderTests(unittest.TestCase):
    def invoke(self, payload):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        source = root / 'context.json'
        source.write_text(json.dumps(payload), encoding='utf-8')
        self.output = root / 'images'
        self.context_sha256 = hashlib.sha256(source.read_bytes()).hexdigest()
        return render(source, self.output)

    def test_unknown_target_preserves_stereochemistry(self):
        result = self.invoke({'format': 'solar-report-context', 'schema_version': 1, 'errors': [],
                              'target': {'validated': {'canonical_isomeric_smiles': 'C[C@@H](O)F',
                                                      'inchi_key': 'OGBOTYGRYZDLMG-UWTATZPHSA-N'}},
                              'selected_route': None})
        self.assertEqual(result['target']['inchikey'], 'OGBOTYGRYZDLMG-UWTATZPHSA-N')
        self.assertIn('target.png', result['outputs'])
        self.assertEqual(result['steps'], [])

    def test_failed_search_does_not_invent_structures(self):
        result = self.invoke({'format': 'solar-report-context', 'schema_version': 1,
                              'errors': [], 'target': None, 'selected_route': None})
        self.assertIsNone(result['target'])
        self.assertEqual(result['outputs'], {})

    def test_rejected_evidence_cannot_render_as_valid(self):
        with self.assertRaisesRegex(ValueError, 'rejected evidence'):
            self.invoke({'format': 'solar-report-context', 'schema_version': 1,
                         'errors': [{'message': 'hash mismatch'}]})

    def test_reaction_png_keeps_step_identity_dependencies_and_hashes(self):
        result = self.invoke({
            'format': 'solar-report-context', 'schema_version': 1,
            'selected_route': {'steps': [
                {'step_id': 'branch', 'depends_on': [], 'reactants': ['CCO', 'CC(=O)O'],
                 'product': 'CC(=O)OCC'},
                {'step_id': 'root', 'depends_on': ['branch'], 'reactants': ['CC(=O)OCC'],
                 'product': 'CC(=O)O'},
            ]},
        })
        self.assertEqual(result['steps'], [
            {'step_id': 'branch', 'depends_on': [], 'image': 'step-01.png', 'forward_order': 1},
            {'step_id': 'root', 'depends_on': ['branch'], 'image': 'step-02.png', 'forward_order': 2},
        ])
        self.assertEqual(result['context_sha256'], self.context_sha256)
        self.assertEqual(set(result['outputs']), {'step-01.png', 'step-02.png'})
        for filename, digest in result['outputs'].items():
            path = self.output / filename
            self.assertEqual(digest, hashlib.sha256(path.read_bytes()).hexdigest())
            with Image.open(path) as image:
                bounds = ImageChops.difference(image, Image.new('RGB', image.size, 'white')).getbbox()
                self.assertEqual(bounds, (24, 24, image.width - 24, image.height - 24))
        self.assertEqual(json.loads((self.output / 'manifest.json').read_text(encoding='utf-8')), result)

    def test_wrapped_reaction_places_every_component_and_operator_in_order(self):
        smiles = ['C', 'CC.O', 'CO', 'C/C=C/C', 'CN', 'C[C@H](O)F', 'CCN', 'C[C@@H](O)F']
        molecules = [Chem.MolFromSmiles(value) for value in smiles]
        expected = [Chem.MolToSmiles(molecule) for molecule in molecules]
        colors = [(0, 0, 30 * index) for index in range(1, len(molecules) + 1)]

        def component_tile(color):
            tile = Image.new('RGB', (400, 300), 'white')
            ImageDraw.Draw(tile).rectangle((100, 100, 139, 123), fill=color)
            return tile

        with patch('scripts.render_context.Draw.MolToImage',
                   side_effect=[component_tile(color) for color in colors]) as draw:
            image = draw_reaction(molecules[:-1], molecules[-1])
        submitted = [Chem.MolToSmiles(call.args[0]) for call in draw.call_args_list]
        self.assertEqual(submitted, expected)

        for index, color in enumerate(colors[:6]):
            row, column = divmod(index, 3)
            self.assertEqual(image.getpixel((24 + 84 * column, 36 + 48 * row)), color)
            plus_x, plus_y = 86 + 84 * column, 36 + 48 * row
            self.assertEqual(image.getpixel((plus_x, plus_y - 8)), (0, 0, 0))
            self.assertEqual(image.getpixel((plus_x + 8, plus_y)), (0, 0, 0))
            self.assertEqual(image.getpixel((plus_x + 8, plus_y - 8)), (255, 255, 255))
        self.assertEqual(image.getpixel((24, 132)), colors[6])
        self.assertEqual(image.getpixel((148, 132)), colors[7])
        self.assertEqual(image.getpixel((132, 132)), (0, 0, 0))
        self.assertEqual(image.getpixel((120, 126)), (0, 0, 0))
        self.assertEqual(image.getpixel((131, 126)), (255, 255, 255))


if __name__ == '__main__':
    unittest.main()
