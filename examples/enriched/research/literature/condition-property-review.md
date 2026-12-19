# Condition and property review

Research notes for the gefitinib and linezolid route pilots. Both condition runs contain the same five transformations. Matching used canonical isomeric product SMILES and the canonical reactant multiset, with reactant order ignored. Gefitinib G1 precedes G2. Linezolid L1 and L2 are parallel branches that converge at L3. [Gefitinib step records](../source-locators.json) · [Linezolid step records](../source-locators.json)

| Step | Target and raw step ID | Product connectivity to check |
| --- | --- | --- |
| G1 | Gefitinib `root.r0.m1.r0` | Quinazoline C4–Cl is replaced by the anilino group. The phenolic OH and the aniline ring’s Cl and F are retained. |
| G2 | Gefitinib `root.r0` | Phenolic O bonds to the terminal carbon of the chloropropyl morpholine free base. The anilino NH is retained in the target. |
| L1 | Linezolid `root.r0.m0.r0` | The side-chain primary amine is acetylated. The oxazolidinone ring NH and C5 configuration are retained. |
| L2 | Linezolid `root.r0.m1.r0` | One aryl F is replaced by morpholine. The other F and aryl Br are retained in the specific isomer in the route. |
| L3 | Linezolid `root.r0` | The oxazolidinone ring N bonds at the aryl Br site. The side-chain acetamide, aryl F and C5 configuration are retained. |

## Ranked candidates

ASKCOS FP-small `fp-small-20191118` returned three candidates per step. Its JSON has no candidate-ID field. Rank is the one-based array position and the links give the zero-based JSON pointer and source line. The run records kelvin. Temperatures below use **°C = K − 273.15**, calculated before rounding. The reagent and reactant amount fields have unverified units. [ASKCOS raw results](../source-locators.json) · [Temperature protocol](../source-locators.json) · [ASKCOS manifest](../source-locators.json)

Parrot returned `top-1` through `top-15` for each reaction. **Parrot temperature is unavailable for every candidate**. Its checkpoint manifest marks temperature unsupported and the CSV has no temperature column. Each model’s rank applies within its own list. The displayed Parrot slots are C for catalyst, S for solvent and R for reagent. Blank slots omit a label. The rows on either side of the table are ordered independently. [Parrot raw CSV](../source-locators.json) · [Parrot manifest](../source-locators.json)

DMF is N,N-dimethylformamide, DCM is dichloromethane, DMSO is dimethyl sulfoxide, TBAI is tetrabutylammonium iodide, and DIPEA is N,N-diisopropylethylamine. `Cl` is the raw token for a hydrogen chloride structure. Its formulation and purpose are unspecified. `[Cu]I` and `I[Cu]I` are kept distinct. The potassium salts use different SMILES representations in the two outputs. The comparison recognizes their compound names while preserving the raw encodings in the linked files.

| Step | ASKCOS rank and source | ASKCOS reagent set | ASKCOS temperature | Parrot rank and source | Parrot populated slots |
| --- | --- | --- | --- | --- | --- |
| G1 | [Rank 1 · `/0/candidates/0`](../source-locators.json) | 2-propanol | 323.758 K → **50.61 °C** | [top-1 · L2](../source-locators.json) | S 2-propanol |
| G1 | [Rank 2 · `/0/candidates/1`](../source-locators.json) | 2-propanol + `Cl` | 320.069 K → **46.92 °C** | [top-2 · L3](../source-locators.json) | S ethanol |
| G1 | [Rank 3 · `/0/candidates/2`](../source-locators.json) | 2-propanol + diethyl ether | 321.774 K → **48.62 °C** | [top-3 · L4](../source-locators.json) | S 2-propanol, R `Cl` |
| G2 | [Rank 1 · `/1/candidates/0`](../source-locators.json) | DMF + K₂CO₃ + TBAI | 360.232 K → **87.08 °C** | [top-1 · L17](../source-locators.json) | S DMF, R K₂CO₃ |
| G2 | [Rank 2 · `/1/candidates/1`](../source-locators.json) | DMF + water + K₂CO₃ + TBAI | 358.487 K → **85.34 °C** | [top-2 · L18](../source-locators.json) | S DMF, R `Cl` + K₂CO₃ |
| G2 | [Rank 3 · `/1/candidates/2`](../source-locators.json) | DMF + K₂CO₃ | 357.970 K → **84.82 °C** | [top-3 · L19](../source-locators.json) | S DMF, R DCM + K₂CO₃ |
| L1 | [Rank 1 · `/2/candidates/0`](../source-locators.json) | Pyridine | 295.992 K → **22.84 °C** | [top-1 · L32](../source-locators.json) | S DCM, R triethylamine |
| L1 | [Rank 2 · `/2/candidates/1`](../source-locators.json) | Pyridine + water | 293.735 K → **20.58 °C** | [top-2 · L33](../source-locators.json) | S pyridine |
| L1 | [Rank 3 · `/2/candidates/2`](../source-locators.json) | DCM + triethylamine | 286.125 K → **12.97 °C** | [top-3 · L34](../source-locators.json) | S DCM, R pyridine |
| L2 | [Rank 1 · `/3/candidates/0`](../source-locators.json) | DMF + water + K₂CO₃ | 366.362 K → **93.21 °C** | [top-1 · L47](../source-locators.json) | S DMF, R K₂CO₃ |
| L2 | [Rank 2 · `/3/candidates/1`](../source-locators.json) | Ethyl acetate + DMSO + water | 407.985 K → **134.84 °C** | [top-2 · L48](../source-locators.json) | S DMSO, R K₂CO₃ |
| L2 | [Rank 3 · `/3/candidates/2`](../source-locators.json) | Ethyl acetate + DMSO | 413.298 K → **140.15 °C** | [top-3 · L49](../source-locators.json) | S acetonitrile, R DIPEA |
| L3 | [Rank 1 · `/4/candidates/0`](../source-locators.json) | 1,4-Dioxane + K₃PO₄ + `[Cu]I` | 365.956 K → **92.81 °C** | [top-1 · L62](../source-locators.json) | C `I[Cu]I`, S 1,4-dioxane, R `N[C@@H]1CCCC[C@H]1N` + K₂CO₃ |
| L3 | [Rank 2 · `/4/candidates/1`](../source-locators.json) | 1,4-Dioxane + K₂CO₃ + `[Cu]I` | 361.763 K → **88.61 °C** | [top-2 · L63](../source-locators.json) | C `[Cu]I`, S 1,4-dioxane, R `N[C@@H]1CCCC[C@H]1N` + K₂CO₃ |
| L3 | [Rank 3 · `/4/candidates/2`](../source-locators.json) | K₃PO₄ + `[Cu]I` | 366.472 K → **93.32 °C** | [top-3 · L64](../source-locators.json) | C `[Cu]I`, S 1,4-dioxane, R `CNCCNC` + K₂CO₃ |

## Condition and property checks

### G1 · Quinazoline substitution

Both rank-1 candidates list 2-propanol alone. ASKCOS rank 2 has the same distinct identities as Parrot [top-3](../source-locators.json), [top-8](../source-locators.json) and [top-12](../source-locators.json). The latter two put `Cl` in the catalyst slot, and top-12 also repeats it in the reagent slot. These assignments leave acid formulation and role unresolved. Sousa reports the **same substrates and unprotected phenol product** in 2-propanol under reflux. This supports the solvent and bond change. ASKCOS rank 1 predicts **50.61 °C**, below the pure-solvent normal BP, and the source used reflux. Rank 3 adds diethyl ether at **48.62 °C**, above neat ether’s **approximately 34.6 °C** normal BP. If ether is present during heating, mixture composition and the reflux or pressure regime matter. Merck’s current aniline MP specification (**42–45 °C**, product 818752) bears on solid charging. Solubility in the candidate mixtures remains unmeasured. [Sousa §IV.3.4, printed p. 70](https://run.unl.pt/server/api/core/bitstreams/209c642a-9375-40b2-9f1b-87eac07d5b3a/content#page=88) · [NIST 2-propanol](https://webbook.nist.gov/cgi/cbook.cgi?ID=C67630&Mask=4) · [NIST diethyl ether](https://webbook.nist.gov/cgi/cbook.cgi?ID=C60297&Mask=4) · [Current Merck product 818752](https://www.sigmaaldrich.com/US/en/product/mm/818752) · [Property comparison](property-comparison.md)

### G2 · Gefitinib ether formation

ASKCOS rank 3 and Parrot top-1 both list DMF and K₂CO₃. ASKCOS ranks 1–2 add TBAI, with water at rank 2. Parrot [top-4](../source-locators.json) also lists water and DMF but uses different slots and has no TBAI token. Water and DCM labels leave the heating-stage mixture, phase behavior and workup boundaries unresolved. Sousa’s **same-substrate** DMF/K₂CO₃ experiment at **80 °C** reported an **N,O-dialkylated major product** for that particular experiment. This is a direct reason to check O-alkylation and anilino-N retention for the candidate sets. The observation does not quantify selectivity for the model candidates. The free-base chloroalkyl reagent has a measured **70–73 °C BP at 0.2 mbar** and a supplier value of **115 °C at 25 mmHg**. Neither pressure matches an assumed atmospheric reaction or provides a normal BP. Verify that material identity is the neutral free base before interpreting any physical-property comparison. [Sousa §II.2.3, Table II.4, printed p. 28](https://run.unl.pt/server/api/core/bitstreams/209c642a-9375-40b2-9f1b-87eac07d5b3a/content#page=46) · [Free-base vacuum distillation, WO2023099462A1, Preparation Example 4](https://patents.google.com/patent/WO2023099462A1/en) · [Property comparison](property-comparison.md)

### L1 · Side-chain acetylation

ASKCOS rank 1 and Parrot top-2 share pyridine. ASKCOS rank 3 and Parrot top-1 share DCM and triethylamine. ASKCOS rank 2 adds water to pyridine at **20.58 °C**. Acetic anhydride hydrolyzes in water, so water during the acetylation and water at workup are distinct interpretations of the token. Its measured normal BP is **about 139 °C** and its VP is **about 5 mmHg at 25 °C**. Use those values for the pure reagent. The SMILES-only estimate of **52.62 °C** BP and **264.18 mmHg** VP does not describe the proposed mixture. EP2899185B1 Ex. 25 supplies an aqueous-workup/acetylation precedent for an **already N-arylated** ring. The pilot substrate still bears a ring NH. Site assignment here requires evidence that acetylation occurred on the side-chain amine and left ring NH and C5 configuration intact. The cited precedent does not settle competition between the two N sites. [EP2899185B1 Ex. 25, pp. 16–17](https://patentimages.storage.googleapis.com/f5/f9/b4/5d9ba99f875c5e/EP2899185B1.pdf#page=16) · [OSHA Method 102](https://www.osha.gov/sites/default/files/methods/osha-102.pdf) · [Property comparison](property-comparison.md)

### L2 · Aryl fluoride substitution

ASKCOS rank 1 has the same DMF, water and K₂CO₃ identities as Parrot [top-6](../source-locators.json). Parrot top-1 omits water, while top-2 and top-3 use different solvent systems. ASKCOS ranks 2–3 contain ethyl acetate with DMSO and predict **134.84 °C** and **140.15 °C**. These are well above the **approximately 77.1 °C** normal BP of neat ethyl acetate. If it is present during heating, verify its role, composition and the pressure or reflux regime before interpreting the temperatures. Neither pure-solvent data nor the candidates identify a mixture bubble point or a vessel pressure. EP2899185B1 Ex. 16 demonstrates selective morpholine substitution of one F on **difluorobenzoic acid**, a different substrate. The pilot needs positional evidence for the replacement of the intended F, retention of the second F and preservation of the aryl Br used in L3. The analogue provides no rate or selectivity outcome for the pilot substrate. [NIST ethyl acetate](https://webbook.nist.gov/cgi/cbook.cgi?ID=C141786&Mask=4) · [EP2899185B1 Ex. 16, p. 14](https://patentimages.storage.googleapis.com/f5/f9/b4/5d9ba99f875c5e/EP2899185B1.pdf#page=14)

### L3 · Ring N-arylation

ASKCOS rank 2 and Parrot top-2 and top-3 share `[Cu]I`, 1,4-dioxane and K₂CO₃. The Parrot candidates also name distinct diamines. Parrot top-1 instead has `I[Cu]I`. Keep catalyst identity and ligand stereochemistry tied to each raw row. ASKCOS rank 3 lacks a solvent token, leaving solvent use unresolved. CN102850288A Example 8 reports a related coupling using CuI, 1,4-dioxane and a racemic cyclohexanediamine with a **Boc-protected** oxazolidinone partner. This is precedent for the copper family. It does not validate the pilot’s acetamide-bearing partner, the Parrot ligand/copper encodings or the candidate temperatures. The two ASKCOS candidates that list dioxane predict **92.81 °C** and **88.61 °C**, compared with the pure-solvent normal BP of **approximately 101.2 °C**. That comparison leaves actual operating pressure unresolved. Check ring-N versus side-chain acetamide-N connectivity, unreacted aryl Br and retained aryl F and C5 stereochemistry. [CN102850288A Ex. 8, original](https://patentimages.storage.googleapis.com/72/ba/9e/d50f5f780aff4d/CN102850288A.pdf) · [Example 8 translation](https://patents.google.com/patent/CN102850288A/en) · [NIST 1,4-dioxane](https://webbook.nist.gov/cgi/cbook.cgi?ID=C123911&Mask=4)

The final APIs’ calculated normal BPs, **555.87 °C for gefitinib** and **519.49 °C for linezolid**, are unverified extrapolations for neat neutral structures. Their measured melting transitions cannot validate those BPs. Thermal decomposition and formulation or solution behavior are separate questions. The EPI values supply no reaction temperature or operating pressure. [Property comparison and calibration](property-comparison.md)

## Parrot ranks 4–15

Each linked line is the original CSV row for the stated step and raw `top-k` value. The first three ranks are linked in the main table. The CSV preserves all slot names, literals and model scores.

| Raw rank | G1 | G2 | L1 | L2 | L3 |
| --- | --- | --- | --- | --- | --- |
| `top-4` | [L5](../source-locators.json) | [L20](../source-locators.json) | [L35](../source-locators.json) | [L50](../source-locators.json) | [L65](../source-locators.json) |
| `top-5` | [L6](../source-locators.json) | [L21](../source-locators.json) | [L36](../source-locators.json) | [L51](../source-locators.json) | [L66](../source-locators.json) |
| `top-6` | [L7](../source-locators.json) | [L22](../source-locators.json) | [L37](../source-locators.json) | [L52](../source-locators.json) | [L67](../source-locators.json) |
| `top-7` | [L8](../source-locators.json) | [L23](../source-locators.json) | [L38](../source-locators.json) | [L53](../source-locators.json) | [L68](../source-locators.json) |
| `top-8` | [L9](../source-locators.json) | [L24](../source-locators.json) | [L39](../source-locators.json) | [L54](../source-locators.json) | [L69](../source-locators.json) |
| `top-9` | [L10](../source-locators.json) | [L25](../source-locators.json) | [L40](../source-locators.json) | [L55](../source-locators.json) | [L70](../source-locators.json) |
| `top-10` | [L11](../source-locators.json) | [L26](../source-locators.json) | [L41](../source-locators.json) | [L56](../source-locators.json) | [L71](../source-locators.json) |
| `top-11` | [L12](../source-locators.json) | [L27](../source-locators.json) | [L42](../source-locators.json) | [L57](../source-locators.json) | [L72](../source-locators.json) |
| `top-12` | [L13](../source-locators.json) | [L28](../source-locators.json) | [L43](../source-locators.json) | [L58](../source-locators.json) | [L73](../source-locators.json) |
| `top-13` | [L14](../source-locators.json) | [L29](../source-locators.json) | [L44](../source-locators.json) | [L59](../source-locators.json) | [L74](../source-locators.json) |
| `top-14` | [L15](../source-locators.json) | [L30](../source-locators.json) | [L45](../source-locators.json) | [L60](../source-locators.json) | [L75](../source-locators.json) |
| `top-15` | [L16](../source-locators.json) | [L31](../source-locators.json) | [L46](../source-locators.json) | [L61](../source-locators.json) | [L76](../source-locators.json) |

## G1 isolated intermediate: primary-source transcription

Sousa §IV.3.4 (printed p. 70, PDF viewer p. 88) reports the condensation of 4-chloro-6-hydroxy-7-methoxyquinazoline (23) with 3-chloro-4-fluoroaniline (19), matching the selected G1 substrates. After 16 h under 2-propanol reflux, filtration and an isopropanol wash afforded white phenolic intermediate 21: 457.5 mg, 1.43 mmol, 93% isolated yield. This is a reported result for intermediate 21 in that experiment, not the final gefitinib API yield or a validation of the current model prediction. [Primary experimental section](https://run.unl.pt/server/api/core/bitstreams/209c642a-9375-40b2-9f1b-87eac07d5b3a/content#page=88)

This is an author-derived transcription checked against the archived original PDF (3,810,741 bytes; SHA-256 `ed25ea100aa8feb32d9f3c74033d7ad069035df4a036dd926644c4f8a6de03e6`). The original PDF and scanned page are not redistributed in this evidence pack.
