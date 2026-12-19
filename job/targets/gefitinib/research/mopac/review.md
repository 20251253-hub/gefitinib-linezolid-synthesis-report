# MOPAC phenol pilot review

MOPAC 23.2.5 reported **pKa 8.167** for hydrogen **H33** on the phenolic oxygen **O22** of the neutral gefitinib route intermediate. The indices are one-based. Both columns of the hydroxyl pKa table agree, and the output and archive agree. The input SDF retains the O22–H33 bond, and O22 remains H33's nearest oxygen in the optimized coordinates. [pKa output, row 249](phenol-pka-results.json) · [Preparation and site mapping](preparation.json)

The saved pKa process exited with code 0 and reported normal termination, SCF achievement, and eigenvector-following geometry convergence. The final gradient norm was **0.94135**, below the **1.00000** cutoff. This run used one preparatory MMFF conformer, ID 1. The version banner and distribution hash were checked against the local release files. The summary records SHA-256 hashes for both raw inputs, outputs, archives, and process records, along with the prepared structure and route provenance. [Calculation summary](phenol-pka-results.json) · [Release and method notes](../source-locators.json)

| Charge result | Value | Source |
| --- | --- | --- |
| Input formal charge | 0 e | Prepared SDF and PM6 input |
| MOPAC `CHARGES` diagnostic | No charged sites flagged | `charge-check.out`, stopped as designed |
| Net atomic partial charge, O22 | −0.448498 e | PM6 output's net atomic charge table |
| Net atomic partial charge, H33 | +0.340732 e | PM6 output's net atomic charge table |

The fractional charges describe the computed electron distribution. The pKa routine recalculates charges using its own parameters. [MOPAC charge diagnostic](https://openmopac.net/Manual/charges.html) · [MOPAC pKa routine](https://github.com/openmopac/mopac/blob/052691223d19935a89f0fe18cd12301bd83e4201/src/output/prtpka.F90#L33-L63)

The optimized SDF uses the ordered Cartesian coordinates from the archive's final geometry block and the atom, bond, and stereochemical records from the input SDF. The parser cross-checked the archive coordinates against the final indexed output block and verified the SDF round-trip. The result has 33 atoms, 35 bonds, the same InChIKey, and a maximum coordinate difference below 0.00005 Å from SDF rounding. [Archive](../source-locators.json) · [Optimized SDF](optimized.sdf)

The result is a single-conformer PM6 estimate for the mapped phenolic site. The run reports aqueous COSMO with a dielectric of 78.4. Parrot listed DMF as a candidate solvent for the route step. The aqueous pKa cannot quantify conversion in DMF or establish a reaction rate or yield. [MOPAC pKa manual](https://openmopac.net/Manual/pka.html) · [MOPAC 23.2.5 dielectric selection](https://github.com/openmopac/mopac/blob/052691223d19935a89f0fe18cd12301bd83e4201/src/input/wrtkey.F90#L1405-L1432) · [Parrot pilot review](../source-locators.json)
