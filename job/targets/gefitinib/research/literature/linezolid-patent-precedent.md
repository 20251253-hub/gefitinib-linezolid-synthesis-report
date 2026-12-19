# CN102850288A Embodiment 1 and linezolid L3

**Finding.** Embodiment 1 is a direct patent precedent for the two L3 substrates and the product. It uses the same (5S) acetamidomethyl oxazolidinone and the same aryl bromide regioisomer, and reports the (5S) linezolid product. Embodiment 8, cited in the earlier condition notes, uses a Boc-protected partner and remains an analogue. [Original Chinese patent, Method One, PDF p. 5](https://patentimages.storage.googleapis.com/72/ba/9e/d50f5f780aff4d/CN102850288A.pdf#page=5) · [Embodiment 1, PDF p. 6](https://patentimages.storage.googleapis.com/72/ba/9e/d50f5f780aff4d/CN102850288A.pdf#page=6)

## Structure match

The substrate and product structures below were checked against the current L3 reaction. RDKit assigns C5 as S for the listed substrate and product.

| Role | Exact L3 structure | Evidence in the original patent |
| --- | --- | --- |
| Oxazolidinone nucleophile | `CC(=O)NC[C@H]1CNC(=O)O1` | Embodiment 1 [0022] charges the acetyl oxazolidinone. The Method One scheme and [0012]–[0014] resolve that shorthand. Compound 1 is the S oxazolidinone with a free ring NH and a C5 `–CH2–NH–G` substituent. `G = Ac` is the acetamidomethyl substrate and leads directly to linezolid. |
| Aryl bromide | `Fc1cc(Br)ccc1N1CCOCC1` | The Method One drawing places F ortho to morpholine and meta to Br, with Br para to morpholine. This is 4-(4-bromo-2-fluorophenyl)morpholine, also named 1-bromo-3-fluoro-4-(morpholin-4-yl)benzene. It agrees with [0022]. The prose in [0012] uses a conflicting `2-fluoro` locant for the bromobenzene name. Use the drawing and [0022] together for the regioisomer. |
| Product | `CC(=O)NC[C@H]1CN(c2ccc(N3CCOCC3)c(F)c2)C(=O)O1` | The direct `G = Ac` branch forms the bond from the oxazolidinone ring N to the aryl carbon that bore Br. Aryl F and the depicted C5 configuration are retained. [0022] names the S acetamide product. The L3 product InChIKey is `TYZROVQLWOKYKF-ZDUSSCGKSA-N`, matching the patent index’s linezolid structure. |

The 0.70 g/4.41 mmol oxazolidinone charge in [0022] is consistent with the L3 substrate’s calculated 158.157 g/mol at the precision reported. The stereo assignment rests on the scheme and [0013], with the mass serving as a composition cross-check. PDF p. 5 is description p. 3/6, and PDF p. 6 is description p. 4/6. [Original scheme and text](https://patentimages.storage.googleapis.com/72/ba/9e/d50f5f780aff4d/CN102850288A.pdf#page=5) · [Patent structure index and machine translation](https://patents.google.com/patent/CN102850288A/en)

## What Embodiment 1 supports

[0021]–[0022] reports 1.31 g of linezolid (88% isolated yield after column purification). The reported system is CuI, K₂CO₃, (±)-1,2-cyclohexanediamine and 1,4-dioxane under nitrogen, at 110 °C for 20 h. The Chinese scan resolves the machine translation’s garbled dioxane name. The embodiment calls the product S and provides no product ee or chiral assay in [0022]. [Embodiment 1, original PDF p. 6](https://patentimages.storage.googleapis.com/72/ba/9e/d50f5f780aff4d/CN102850288A.pdf#page=6)

Use the 88% as a literature isolated yield for this specific L3 transformation and patent protocol. Keep current L3 yield applicability `unknown` and validated yield `null`. The patent’s racemic ligand description does not establish the identity or efficacy of the exact Parrot ligand encodings, and its 110 °C does not validate any ASKCOS candidate temperature. The earlier note’s scope statement remains valid for the Boc example alone. [Embodiment 8, [0035]–[0036], PDF pp. 7–8](https://patentimages.storage.googleapis.com/72/ba/9e/d50f5f780aff4d/CN102850288A.pdf#page=7)
