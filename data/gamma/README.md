# Project Gamma (blind held-out test set)

Synthetic, fictional documents (all companies, people and emails are made up; `.example.com`). Trade: electric-drive fire pump sets (spec section 21 30 00). Built by an AI teammate subagent that was blind to the agent code and prompts. Purpose: measure spec-compliance checking on documents nobody tuned the agent on. The agent must never read this file or `ground_truth/`.

Answer key (`ground_truth/spec_compliance.json`) was written before any run, under this rule: every feature, component, material or certification a requirement lists must be stated; parts implied by a rating or designation, tolerances, test methods and reference conditions need not be. A stated failing value is a deviation (outranks missing); no statement, or a listed part never mentioned, is missing.

14 requirements. Layouts: G1 tabular, G2 prose, G3 mixed.

| Vendor | Deviations | Missing | Traps (compliant) |
|---|---|---|---|
| G1 Harbor Flow Systems | none | 2.4.B (discharge cone never mentioned) | warranty "2 years" = 24 months; NEMA 4X satisfies NEMA 4 water-tight |
| G2 Cedarline Pumpworks | 2.1.B (100 psi), 2.1.D (150% churn), 2.2.A (cast-iron impeller) | 1.3.B (no test report), 2.5.A (FM not stated) | 50 L/s = 793 gpm ok; 11 gpm jockey ok; 30 months ok |
| G3 Tallgrass Hydraulics | 1.3.A (18 months), 2.4.A (0.5 L/s = 7.9 gpm) | 2.3.B (enclosure not stated), 2.3.C (no weekly-test timer) | marginal passes 750 gpm / 112 psi / 66% / 135% |

Marketing filler in each submittal is irrelevant. No bid PDFs (validator did not need them).
