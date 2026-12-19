# Gefitinib·linezolid 구조 식별자와 합성 경로 근거

_유기합성 기말 프로젝트 1차 자료 · 2026-12-01 KST · 공개 특허 2건과 구조 API_

---

## 🧪 최종 표적 구조

두 표적 모두 PubChem에서 형식전하 0, 공유결합 성분 1개로 기록된 중성 모체다. 표의 입체 SMILES는 PubChem PUG REST의 `SMILES` 필드 원문이다. `ConnectivitySMILES`는 연결성 비교용이다. ChEMBL의 표준 InChI와 InChIKey는 각각 PubChem 결과와 일치한다. [^pubchem-gefitinib] [^pubchem-linezolid] [^pubchem-records] [^chembl]

| 표적 | PubChem CID · ChEMBL | 분자식 | 표준 InChIKey | PubChem 입체 SMILES |
| --- | --- | --- | --- | --- |
| Gefitinib | 123631 · CHEMBL939 | C22H24ClFN4O3 | `XGALLCVXEZPNRQ-UHFFFAOYSA-N` | `COC1=C(C=C2C(=C1)N=CN=C2NC3=CC(=C(C=C3)F)Cl)OCCCN4CCOCC4` |
| Linezolid | 441401 · CHEMBL126 | C16H20FN3O4 | `TYZROVQLWOKYKF-ZDUSSCGKSA-N` | `CC(=O)NC[C@H]1CN(C(=O)O1)C2=CC(=C(C=C2)N3CCOCC3)F` |

- **Gefitinib**은 유리염기로 기록한다. 분자식의 Cl은 아닐린 고리에 공유결합한 염소다. PubChem은 원자·결합 입체중심을 모두 0개로 기록하며, 두 SMILES 필드가 동일하다. 특허 Formula I 도면도 중성 모체를 표시한다. 실시예 1 고체의 염 형태는 아래에 별도로 표시했다. [^pubchem-gefitinib] [^pubchem-records] [^wo-scheme] [^wo-examples]
- **Linezolid**는 옥사졸리디논 C5가 **(5S)**인 중성 모체다. PubChem의 정의된 원자 입체중심은 1개다. 연결성 SMILES `CC(=O)NCC1CN(C(=O)O1)C2=CC(=C(C=C2)N3CCOCC3)F`에는 그 정보가 없으므로 입체 구조 대조에는 표의 `SMILES`를 사용한다. EP 특허 도면에서 염화물 반대 이온이 붙은 구조는 아세틸화 전 **아민 (11)**이고, 최종 아세트아미드 **(9)**는 중성 구조로 그려져 있다. [^pubchem-linezolid] [^pubchem-records] [^ep-scheme]

## ⚗️ Gefitinib · WO2008125867A2

2008-10-23 공개본의 **Scheme 3**과 실시예 7→6→5(a)→5(bi)→4→3→2→1을 연결했다. 아래의 p.는 특허 인쇄 쪽수이며, 이 PDF에서는 뷰어 쪽수가 1쪽 더 크다. 구조 표기는 Formula II–VII와 I의 도면 및 실시예의 명칭을 따른다. [^wo-scheme] [^wo-examples]

```mermaid
flowchart TB
    accTitle: Gefitinib Scheme 3 전체 경로
    accDescr: 이소바닐린에서 출발해 여덟 변환을 거쳐 특허 Formula I에 도달한다.
    isovanillin["이소바닐린"] -->|G01| formula_ii["Formula II · 니트로 알데하이드"]
    formula_ii -->|G02| formula_iii["Formula III · 클로로프로폭시 니트로 알데하이드"]
    formula_iii -->|G03| nitro_acid["니트로 벤조산"]
    nitro_acid -->|G04| formula_iv["Formula IV · 아미노 벤조산"]
    formula_iv -->|G05| formula_v["Formula V · 퀴나졸리논"]
    formula_v -->|G06| formula_vi["Formula VI · 4-클로로퀴나졸린"]
    formula_vi -->|G07| formula_vii["Formula VII · 모르폴린 곁사슬"]
    formula_vii -->|G08| gefitinib["Formula I · Gefitinib"]
```

| 단계 · 특허 위치 | 반응물 → 생성물 | 실시예 조건 | 보고 수율과 근거 |
| --- | --- | --- | --- |
| G01 · a · Ex. 7, p. 25 | 이소바닐린(3-하이드록시-4-메톡시벤즈알데하이드) → 니트로이소바닐린 **II**. 도면에서 NO₂와 CHO가 인접한다. | 질산/아세트산, −5–0 °C에서 질산 첨가 후 25–30 °C에서 12시간 | **65%**, 재결정 후 분리 423 g. 위치 명칭 불일치는 아래 참조. [^wo-scheme] [^wo-examples] |
| G02 · b · Ex. 6, pp. 24–25 | **II** + 1-브로모-3-클로로프로페인 → 3-(3-클로로프로폭시)-4-메톡시-6-니트로벤즈알데하이드 **III**. 페놀 OH가 Ar–O–(CH₂)₃–Cl로 바뀐다. | K₂CO₃, 아세토니트릴 환류 4시간 | **92%**, 결정 분리 638 g. [^wo-scheme] [^wo-examples] |
| G03 · c(1) · Ex. 5(a), p. 23 | **III** → 3-(3-클로로프로폭시)-4-메톡시-6-니트로벤조산. CHO가 COOH로 산화된다. | H₂O₂, NaOH/메탄올, 45 °C, pH 10.5–11.5에서 3–4시간 첨가 후 산성화 | **86%**, 고체 분리 510 g. [^wo-examples] |
| G04 · c(2) · Ex. 5(bi), pp. 23–24 | G03의 니트로산 → 2-아미노-5-(3-클로로프로폭시)-4-메톡시벤조산 **IV** | H₂/Pd-C, 에틸아세테이트, 35–40 °C, 3–4시간. 압력 원문 표기는 `5–6 kg`이며 면적 단위는 미기재. | **90%**, 고체 분리 403 g. [^wo-examples] |
| G05 · d · Ex. 4, p. 23 | **IV** → 6-(3-클로로프로폭시)-7-메톡시퀴나졸린-4(3H)-온 **V** | 포름아미드·포름산암모늄, 170–180 °C, 3–4시간 | **90%**, 여과로 분리 420 g. [^wo-examples] |
| G06 · e · Ex. 3, pp. 22–23 | **V** → 4-클로로-6-(3-클로로프로폭시)-7-메톡시퀴나졸린 **VI** | SOCl₂/DMF, 환류 7–8시간 | **95%**, 고체 분리 406 g. [^wo-examples] |
| G07 · f · Ex. 2, p. 22 | **VI** + 모르폴린 → 4-클로로-7-메톡시-6-[3-(모르폴린-4-일)프로폭시]퀴나졸린 **VII**. 곁사슬 Cl만 치환된다. | DMF, 70–75 °C, 6–8시간 | **85%**, 추출·농축 회수 200 g. 이 실시예의 순도는 미기재. [^wo-scheme] [^wo-examples] |
| G08 · g · Ex. 1, p. 22 | **VII** + 3-클로로-4-플루오로아닐린 → **I**. 퀴나졸린 C4–Cl이 아닐리노기로 치환되며 아닐린 고리의 Cl과 F는 유지된다. | 메탄올 환류 6시간, HCl 후처리, 톨루엔/메탄올 처리 | **70%**, 특허에서 Formula I로 기재한 분리 고체 183 g. 최종 염 형태의 분석 근거는 아래 참조. [^wo-scheme] [^wo-examples] |

**구조 매핑 확인 사항**

- **G01–G03 위치 번호.** 실시예 7과 p. 16 본문은 **II**를 `5-nitro isovanillin`이라 부르지만, Scheme 3과 p. 16의 그림에서는 NO₂가 CHO에 인접한다. CHO를 C1로 두고 NO₂ 방향으로 번호를 붙이면 II는 **5-하이드록시-4-메톡시-2-니트로벤즈알데하이드**에 해당한다. 바로 다음 O-알킬화의 Formula III도 같은 도면 배열을 유지한다. III의 본문에는 `6-nitro`와 `2-nitro` 표기가 섞여 있어 Formula 번호와 도면을 구조 기준으로 삼는다. 이 실시예에는 니트로 위치이성질체 분포가 기재되어 있지 않다. [^wo-scheme] [^wo-examples]
- **G08 최종 고체 형태 미확정.** Scheme 3의 표적과 실시예 제목은 Formula I이다. 실시예 1은 HCl 첨가를 기록하고 이후 명시적 중화 또는 고체의 염 조성 분석을 제시하지 않는다. 따라서 70%는 특허의 분리 수치로 보존하고, 구조 입력은 위에서 확인한 중성 모체를 사용한다. [^wo-scheme] [^wo-examples]

## ⚗️ Linezolid · EP2899185B1

2018-01-31 공고본의 [0057]–[0059] 수렴 경로와 [0063], [0065]를 기준으로 실시예를 연결했다. 아래의 p.는 특허 인쇄 쪽수와 PDF 뷰어 쪽수가 같다. (16)과 (17)은 실시예에서 4-클로로벤질리덴 보호기를 사용하는 경우다. [^ep-scheme] [^ep-epoxide]

```mermaid
flowchart TB
    accTitle: Linezolid 수렴 합성 전체 경로
    accDescr: 아실 아지드 분기와 키랄 에폭사이드 분기가 옥사졸리디논 앞에서 합류한다.
    aryl_start["3,4-디플루오로벤조산"] -->|L01| aryl_acid["벤조산 (14)"]
    aryl_acid -->|L02| acyl_azide["아실 아지드 (15)"]
    chiral_start["(S)-에피클로로히드린"] -->|L03| chlorohydrin["클로로하이드린 (18)"]
    chlorohydrin -->|L04| epoxide["키랄 에폭사이드 (16)"]
    acyl_azide -->|L05| ring_product["옥사졸리디논 (17)"]
    epoxide -->|L05| ring_product
    ring_product -->|L06| linezolid["(5S)-Linezolid (9)"]
```

| 단계 · 특허 위치 | 반응물 → 생성물 | 실시예 조건 | 보고 수율과 근거 |
| --- | --- | --- | --- |
| L01 · Ex. 16, p. 14 [0082] | 3,4-디플루오로벤조산 + 모르폴린 → 3-플루오로-4-(모르폴린-4-일)벤조산 **(14)**. 카복실기 기준 C4의 F가 치환된다. | 모르폴린 중 환류, 29시간 시료에서 출발물질 소실 확인 후 산성화·에탄올 재결정 | **77%**, 고체 분리 172.5 g. [^ep-scheme] [^ep-aryl] |
| L02 · Ex. 18, pp. 14–15 [0084] | **(14)** → 3-플루오로-4-(모르폴린-4-일)벤조일 클로라이드 **(22)** → 대응 벤조일 아지드 **(15)**. 말단기가 COOH → COCl → C(O)N₃로 바뀐다. | PCl₅/디클로로메탄 완만한 환류 90분, 이어 NaN₃/아세톤·물 상온 약 1시간 | **92%**, (15) 결정 분리 2.3 g. (22)의 별도 수율은 미기재. [^ep-scheme] [^ep-aryl] |
| L03 · Ex. 27, p. 17 [0093] | (S)-에피클로로히드린 + 4-클로로벤즈알데하이드 + 수성 암모니아 → (S)-(E,Z)-1-(4-클로로벤질리덴아미노)-3-클로로프로판-2-올 **(18)** | 에탄올, 40 °C 물중탕 6시간 후 상온 하룻밤 | **72%**, 헥세인에서 결정 분리 9.0 g. [^ep-epoxide] |
| L04 · Ex. 30, p. 18 [0096] | **(18)** → (S)-(E,Z)-N-(4-클로로벤질리덴)-1-(옥시란-2-일)메탄아민 **(16)**. 에폭사이드가 다시 형성된다. | K₂CO₃/메탄올, 2시간 후 GCMS상 완전 전환. 반응온도는 미기재. | **92%**, 후처리 후 오일 회수 6.9 g. GCMS 전환 기록과 회수 수율은 별개다. [^ep-epoxide] |
| L05 · Ex. 23, pp. 15–16 [0089] | **(15)** + **(16)** → (S)-(E,Z)-5-[(4-클로로벤질리덴아미노)메틸]-3-[3-플루오로-4-(모르폴린-4-일)페닐]옥사졸리딘-2-온 **(17)**. 아릴 이소시아네이트 **(6)**는 특허가 제안한 반응 중간체다. | 무수 LiBr·트리-*n*-부틸포스핀 옥사이드, *o*-자일렌 환류, 첨가 1시간 후 추가 환류 30분 | **59.3%**, 재결정 후 분리 89.2 g. 이 실시예에서 (6)의 별도 분리·수율은 미기재. [^ep-scheme] [^ep-ring] |
| L06 · Ex. 25, pp. 16–17 [0091] | **(17)** → (S)-5-(아미노메틸)-3-[3-플루오로-4-(모르폴린-4-일)페닐]옥사졸리딘-2-온 **(11)** → 해당 N-아세트아미드 **(9)**, linezolid | 수성 HCl/디클로로메탄에서 상온 가수분해, 약 pH 7로 중화 후 Ac₂O를 넣고 상온 1시간, 에틸아세테이트 재결정 | **84%**, 가수분해와 아세틸화를 합친 분리 수율 57.7 g. (11)의 별도 수율 미기재. 생성물의 키랄 크로마토그래피는 **>98% ee**로 기재. [^ep-scheme] [^ep-ring] |

**구조 매핑 확인 사항**

- **L05의 (6)** 전환은 [0059]에 제안된 해석이다. 실시예 21은 분리된 (6)을 투입하는 별도 고리화 조건을 제공한다. 실시예 23에는 두 촉매의 질량과 괄호 속 mmol이 서로 맞지 않으므로 촉매 당량은 미확정으로 둔다. [^ep-scheme] [^ep-ring]
- **L03–L05의 E/Z.** 특허는 (18), (16), (17)을 E/Z로 기재한다. [0063]에 E형 우세 가능성이 언급되지만, 이 연결 경로의 각 실시예에 특정 E/Z 비율을 배정할 근거는 확인되지 않았다. 최종 (9)의 C5 입체화학과 중간체의 이민 기하를 각각 보존한다. [^ep-scheme] [^ep-ring] [^ep-epoxide]
- **전체 수율.** [0065]는 이 두 출발물질을 쓰는 수렴 경로의 한 실시 형태에 전체 수율 **34.7%**를 제시한다. 표는 서로 다른 실시예를 화합물 번호로 연결한 것이며, 동일 배치를 끝까지 추적하는 근거는 확인되지 않았다. [^ep-scheme] [^ep-aryl] [^ep-ring] [^ep-epoxide]

## 📋 재현에 넘길 범위

- 전체 문헌 경로를 기준으로 삼는다. 표의 G01–G08과 L01–L06은 평가용 단계 ID이며 특허 단계·화합물 번호는 별도로 보존했다.
- 두 표적의 SMILES는 API에서 확인한 문자열이다. 특허 중간체에는 확인한 구조 도면, 화합물 번호, 이름을 기록했다. 중간체 SMILES와 원자 매핑은 미확정이다.
- 모델 지원 여부와 성공 가능성은 미검증이다. 평가 때는 염·중성 표적과 입체화학을 대조하고, 문헌에서 수율이 묶인 변환은 해당 수율 범위를 유지한다. 실패·미지원 단계도 전체 경로 기록에 포함한다.

[^pubchem-gefitinib]: NCBI PubChem PUG REST, [Gefitinib 구조 속성 JSON](https://pubchem.ncbi.nlm.nih.gov/rest/pug/compound/name/gefitinib/property/Title,SMILES,ConnectivitySMILES,InChIKey,InChI,MolecularFormula,IUPACName/JSON).
[^pubchem-linezolid]: NCBI PubChem PUG REST, [Linezolid 구조 속성 JSON](https://pubchem.ncbi.nlm.nih.gov/rest/pug/compound/name/linezolid/property/Title,SMILES,ConnectivitySMILES,InChIKey,InChI,MolecularFormula,IUPACName/JSON).
[^pubchem-records]: NCBI PubChem PUG REST 전체 레코드의 전하·입체 카운트. [CID 123631 JSON](https://pubchem.ncbi.nlm.nih.gov/rest/pug/compound/cid/123631/JSON) · [CID 441401 JSON](https://pubchem.ncbi.nlm.nih.gov/rest/pug/compound/cid/441401/JSON).
[^chembl]: EMBL-EBI ChEMBL 구조 API. [CHEMBL939 JSON](https://www.ebi.ac.uk/chembl/api/data/molecule/CHEMBL939.json) · [CHEMBL126 JSON](https://www.ebi.ac.uk/chembl/api/data/molecule/CHEMBL126.json).
[^wo-scheme]: WO2008125867A2 원문 PDF, [Formula I, 인쇄 p. 1](https://patentimages.storage.googleapis.com/ac/df/03/69676f89f200cb/WO2008125867A2.pdf#page=2) · [Scheme 3과 Formula II·III·IV, 인쇄 pp. 15–16](https://patentimages.storage.googleapis.com/ac/df/03/69676f89f200cb/WO2008125867A2.pdf#page=16).
[^wo-examples]: WO2008125867A2 원문 PDF, [실시예 1–7, 인쇄 pp. 22–25](https://patentimages.storage.googleapis.com/ac/df/03/69676f89f200cb/WO2008125867A2.pdf#page=23).
[^ep-scheme]: EP2899185B1 원문 PDF, [수렴 경로와 구조 도면, pp. 7–10, 문단 0057–0065](https://patentimages.storage.googleapis.com/f5/f9/b4/5d9ba99f875c5e/EP2899185B1.pdf#page=7).
[^ep-aryl]: EP2899185B1 원문 PDF, [실시예 16·18, pp. 14–15](https://patentimages.storage.googleapis.com/f5/f9/b4/5d9ba99f875c5e/EP2899185B1.pdf#page=14).
[^ep-ring]: EP2899185B1 원문 PDF, [실시예 21·23·25, pp. 15–17](https://patentimages.storage.googleapis.com/f5/f9/b4/5d9ba99f875c5e/EP2899185B1.pdf#page=15).
[^ep-epoxide]: EP2899185B1 원문 PDF, [실시예 27·30, pp. 17–18](https://patentimages.storage.googleapis.com/f5/f9/b4/5d9ba99f875c5e/EP2899185B1.pdf#page=17).
