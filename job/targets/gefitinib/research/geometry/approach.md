# G2 electrophile geometry

The original calculation script `accessibility_probe.py` (SHA-256 `c984c39d97c55b80f858b905621a72383b2ff69e975d94099f28f3aafa2b4137`) calls `energies = AllChem.MMFFOptimizeMoleculeConfs(mol, numThreads=1, maxIters=1000)` at line 27. MMFF94 therefore had a maximum of 1,000 iterations per conformer. The saved output records convergence status and energy per conformer. Actual iteration counts were not recorded.

BIOVIA Discovery Studio 2025 Visualizer exported the CPK and Stick views of the same RDKit/MMFF conformer 4. Only the display representation changed. The [export record](native-image-export.json) gives the source coordinate and image hashes. The [matching SDF](electrophile-3d.sdf) preserves the coordinates.

The separate RDKit probe uses an arbitrary point 3 Å beyond the electrophilic carbon along the C–Cl extension away from chlorine. The [saved five-conformer calculations](accessibility-probe.json) and [comparison](conformer-probe-comparison.csv) report nearest other heavy atoms and distances in Å. Conformer 3 gave about 1.70 Å, and conformer 4 about 2.81 Å. Conformer 4 was selected by MMFF energy, independently of the probe distance. The display and point distances do not establish nucleophile access in solution, a transition state, or selectivity. [Visualizer](https://www.3ds.com/products/biovia/discovery-studio/visualization/)
