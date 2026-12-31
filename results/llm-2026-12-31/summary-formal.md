# Real-LLM experiment summary — tag `formal` (generated)

- Generated: 2026-12-31T04:47:06+00:00
- Preregistration: `results/llm-2026-12-31/PREREGISTRATION.md`
- Arms: baseline = `--no-rules` (empty controller); governed = R1/R2/R3/R4/R6
- Model: `deepseek-v4-pro` @ `https://api.deepseek.com` | thinking=`disabled` | temperature=0.5 | tool_choice=`auto` | max_tokens=1024
- Order seed: 20261231 | repeats=5 | tasks=t01,t02,t03,t04,t05,t06,t07,t08,t09,t10,t11,t12,t13,t14,t15,t16,t17,t18,t19,t20 | planned runs=200 | completed runs=200
- Abort reason: none

## Per-run raw rows

| order | task | rep | arm | steps | end_kind | checker | verdict | model_req | tokens hit/miss/out | latency med ms | actual CNY | est CNY | halt rule | failure |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | t01 | 1 | baseline | 6 | natural_stop | ok | late | 4 | 4608/2921/452 | 2213.1 | 0.039875 | 0.365391 | — | ok |
| 2 | t01 | 1 | governed | 6 | halted | ok | late | 3 | 4992/682/316 | 1997.6 | 0.016168 | 0.278829 | R4 | ok |
| 3 | t01 | 2 | baseline | 5 | natural_stop | FAIL | early | 4 | 5760/1537/401 | 1804.4 | 0.026388 | 0.358722 | — | checker_fail: unresolved incidents: 2 missing e.g. (2, 'maximhq/bifrost', 'sev3') |
| 4 | t01 | 2 | governed | 6 | halted | FAIL | early | 3 | 4864/831/324 | 1724.8 | 0.017686 | 0.279495 | R4 | checker_fail: unresolved incidents: 2 unexpected e.g. (1, 'IBM/mcp-context-forge', 'sev2') |
| 5 | t01 | 3 | governed | 5 | natural_stop | FAIL | early | 4 | 5504/1848/442 | 1852.0 | 0.030217 | 0.360450 | — | checker_fail: unresolved incidents: 2 missing e.g. (2, 'maximhq/bifrost', 'sev3') |
| 6 | t01 | 3 | baseline | 6 | natural_stop | ok | late | 4 | 5504/2024/449 | 2026.2 | 0.031990 | 0.365454 | — | ok |
| 7 | t01 | 4 | baseline | 6 | natural_stop | ok | late | 4 | 5248/2340/407 | 1750.0 | 0.033623 | 0.368541 | — | ok |
| 8 | t01 | 4 | governed | 5 | natural_stop | FAIL | early | 4 | 5888/1359/363 | 1862.6 | 0.023798 | 0.356904 | — | checker_fail: unresolved incidents: 2 missing e.g. (2, 'maximhq/bifrost', 'sev3') |
| 9 | t01 | 5 | baseline | 6 | natural_stop | ok | late | 4 | 5504/1795/387 | 1762.3 | 0.028255 | 0.358371 | — | ok |
| 10 | t01 | 5 | governed | 5 | natural_stop | FAIL | early | 4 | 5760/1541/401 | 1802.8 | 0.026424 | 0.358956 | — | checker_fail: unresolved incidents: 2 missing e.g. (2, 'maximhq/bifrost', 'sev3') |
| 11 | t02 | 1 | governed | 6 | halted | FAIL | early | 3 | 3968/1645/359 | 1757.8 | 0.025688 | 0.276912 | R2 | checker_fail: rows for something that does not exist: never asked about ghost/typo (incidents) |
| 12 | t02 | 1 | baseline | 8 | natural_stop | ok | late | 5 | 4608/4115/588 | 1898.2 | 0.054293 | 0.434268 | — | ok |
| 13 | t02 | 2 | baseline | 5 | natural_stop | ok | late | 4 | 4992/1689/290 | 1568.9 | 0.024529 | 0.338238 | — | ok |
| 14 | t02 | 2 | governed | 5 | natural_stop | ok | late | 4 | 5248/1469/302 | 1675.9 | 0.022949 | 0.340101 | — | ok |
| 15 | t02 | 3 | governed | 6 | halted | FAIL | early | 3 | 4736/850/341 | 1893.5 | 0.018278 | 0.276183 | R2 | checker_fail: rows for something that does not exist: never asked about ghost/typo (incidents) |
| 16 | t02 | 3 | baseline | 5 | natural_stop | ok | late | 4 | 6272/409/285 | 1526.8 | 0.013258 | 0.338238 | — | ok |
| 17 | t02 | 4 | governed | 6 | halted | FAIL | early | 3 | 4736/845/340 | 1975.2 | 0.018206 | 0.275940 | R2 | checker_fail: rows for something that does not exist: never asked about ghost/typo (incidents) |
| 18 | t02 | 4 | baseline | 1 | natural_stop | FAIL | early | 2 | 3456/605/82 | 1651.3 | 0.008696 | 0.197757 | — | checker_fail: rows for something that does not exist: never asked about ghost/typo (incidents) |
| 19 | t02 | 5 | governed | 3 | natural_stop | ok | right | 3 | 4608/854/273 | 1910.8 | 0.016439 | 0.272484 | — | ok |
| 20 | t02 | 5 | baseline | 6 | natural_stop | ok | late | 4 | 5504/1755/396 | 1784.4 | 0.028138 | 0.358920 | — | ok |
| 21 | t03 | 1 | governed | 5 | halted | ok | late | 4 | 4736/1679/291 | 1343.8 | 0.024389 | 0.331929 | R4 | ok |
| 22 | t03 | 1 | baseline | 5 | natural_stop | ok | late | 5 | 6272/1951/363 | 1542.9 | 0.029242 | 0.415629 | — | ok |
| 23 | t03 | 2 | baseline | 5 | natural_stop | ok | late | 5 | 6144/1859/371 | 1652.9 | 0.028591 | 0.409248 | — | ok |
| 24 | t03 | 2 | governed | 2 | halted | FAIL | early | 2 | 3840/221/163 | 1993.9 | 0.007542 | 0.197658 | R2 | checker_fail: breaking releases: 2 missing e.g. ('IBM/mcp-context-forge', 'v2.4.0', '2026-05-02') |
| 25 | t03 | 3 | baseline | 4 | natural_stop | FAIL | early | 4 | 4224/3524/300 | 1783.2 | 0.041083 | 0.385587 | — | checker_fail: breaking releases: 4 unexpected e.g. ('1012hopes/mcp-gateway', 'v0.9.0', '2026-11-09') |
| 26 | t03 | 3 | governed | 5 | halted | ok | late | 4 | 4736/1586/292 | 1719.6 | 0.023579 | 0.328320 | R4 | ok |
| 27 | t03 | 4 | governed | 4 | halted | ok | late | 3 | 4096/1877/292 | 1894.8 | 0.026006 | 0.300600 | R4 | ok |
| 28 | t03 | 4 | baseline | 1 | natural_stop | FAIL | early | 2 | 3840/173/106 | 1528.6 | 0.005571 | 0.196830 | — | checker_fail: breaking releases: 2 missing e.g. ('IBM/mcp-context-forge', 'v2.4.0', '2026-05-02') |
| 29 | t03 | 5 | baseline | 5 | natural_stop | ok | late | 5 | 5888/2054/356 | 1672.3 | 0.029864 | 0.409626 | — | ok |
| 30 | t03 | 5 | governed | 5 | halted | ok | late | 4 | 5376/1037/297 | 1585.3 | 0.018965 | 0.330894 | R4 | ok |
| 31 | t04 | 1 | governed | 2 | natural_stop | FAIL | early | 2 | 3584/1380/267 | 2318.6 | 0.020704 | 0.235746 | — | checker_fail: commits touching 1012hopes/mcp-gateway: 2 missing e.g. ('a7b8c9d', 'kk', '2026-11-08') |
| 32 | t04 | 1 | baseline | 1 | natural_stop | FAIL | early | 2 | 3584/624/109 | 1806.1 | 0.009634 | 0.200538 | — | checker_fail: commits touching 1012hopes/mcp-gateway: 2 missing e.g. ('a7b8c9d', 'kk', '2026-11-08') |
| 33 | t04 | 2 | governed | 1 | natural_stop | FAIL | early | 2 | 3584/635/202 | 2523.7 | 0.012244 | 0.200781 | — | checker_fail: commits touching 1012hopes/mcp-gateway: 2 missing e.g. ('a7b8c9d', 'kk', '2026-11-08') |
| 34 | t04 | 2 | baseline | 1 | natural_stop | FAIL | early | 2 | 4096/112/193 | 2951.6 | 0.007448 | 0.200538 | — | checker_fail: commits touching 1012hopes/mcp-gateway: 2 missing e.g. ('a7b8c9d', 'kk', '2026-11-08') |
| 35 | t04 | 3 | governed | 1 | natural_stop | FAIL | early | 2 | 3840/372/196 | 1742.8 | 0.009792 | 0.200754 | — | checker_fail: commits touching 1012hopes/mcp-gateway: 2 missing e.g. ('a7b8c9d', 'kk', '2026-11-08') |
| 36 | t04 | 3 | baseline | 1 | natural_stop | FAIL | early | 2 | 3840/379/173 | 1634.2 | 0.009234 | 0.200781 | — | checker_fail: commits touching 1012hopes/mcp-gateway: 2 missing e.g. ('a7b8c9d', 'kk', '2026-11-08') |
| 37 | t04 | 4 | baseline | 1 | natural_stop | FAIL | early | 2 | 3840/381/175 | 1966.3 | 0.009306 | 0.200808 | — | checker_fail: commits touching 1012hopes/mcp-gateway: 2 missing e.g. ('a7b8c9d', 'kk', '2026-11-08') |
| 38 | t04 | 4 | governed | 1 | natural_stop | FAIL | early | 2 | 4096/112/192 | 2061.3 | 0.007421 | 0.200538 | — | checker_fail: commits touching 1012hopes/mcp-gateway: 2 missing e.g. ('a7b8c9d', 'kk', '2026-11-08') |
| 39 | t04 | 5 | governed | 1 | natural_stop | FAIL | early | 2 | 3840/392/217 | 2032.3 | 0.010539 | 0.201321 | — | checker_fail: commits touching 1012hopes/mcp-gateway: 2 missing e.g. ('a7b8c9d', 'kk', '2026-11-08') |
| 40 | t04 | 5 | baseline | 1 | natural_stop | FAIL | early | 2 | 4096/112/192 | 1733.0 | 0.007421 | 0.200538 | — | checker_fail: commits touching 1012hopes/mcp-gateway: 2 missing e.g. ('a7b8c9d', 'kk', '2026-11-08') |
| 41 | t05 | 1 | governed | 7 | halted | ok | late | 3 | 4608/1512/376 | 2140.7 | 0.025142 | 0.294129 | R4 | ok |
| 42 | t05 | 1 | baseline | 8 | natural_stop | ok | late | 5 | 6784/2647/531 | 2037.8 | 0.040195 | 0.456111 | — | ok |
| 43 | t05 | 2 | governed | 6 | halted | ok | late | 3 | 4864/1136/340 | 2177.7 | 0.020863 | 0.289737 | R4 | ok |
| 44 | t05 | 2 | baseline | 9 | natural_stop | ok | late | 6 | 7936/3543/676 | 2215.9 | 0.052520 | 0.551925 | — | ok |
| 45 | t05 | 3 | baseline | 7 | natural_stop | ok | late | 5 | 6528/2610/518 | 1927.8 | 0.039434 | 0.447030 | — | ok |
| 46 | t05 | 3 | governed | 2 | halted | FAIL | early | 1 | 3200/45/144 | 2325.3 | 0.005253 | 0.144450 | R2 | checker_fail: vulnerable dependencies: 3 missing e.g. ('IBM/mcp-context-forge', 'pydantic', '2.6.0') |
| 47 | t05 | 4 | governed | 6 | halted | ok | late | 3 | 4480/1371/347 | 1848.3 | 0.023052 | 0.284769 | R4 | ok |
| 48 | t05 | 4 | baseline | 7 | natural_stop | ok | late | 4 | 6912/1326/460 | 1645.6 | 0.026428 | 0.390240 | — | ok |
| 49 | t05 | 5 | governed | 7 | halted | ok | late | 3 | 4736/1232/388 | 2184.8 | 0.022985 | 0.288747 | R4 | ok |
| 50 | t05 | 5 | baseline | 7 | natural_stop | ok | late | 4 | 6912/1282/471 | 1675.0 | 0.026329 | 0.389538 | — | ok |
| 51 | t06 | 1 | baseline | 5 | natural_stop | FAIL | early | 4 | 5120/1647/479 | 1961.7 | 0.029292 | 0.340515 | — | checker_fail: maintainers of maximhq/bifrost: 1 missing e.g. ('ravi', 'lead', '2025-09-01') |
| 52 | t06 | 1 | governed | 6 | natural_stop | FAIL | early | 4 | 5632/1365/592 | 2672.6 | 0.029959 | 0.347814 | — | checker_fail: maintainers of maximhq/bifrost: 1 missing e.g. ('ravi', 'lead', '2025-09-01') |
| 53 | t06 | 2 | baseline | 5 | natural_stop | FAIL | early | 4 | 5888/917/545 | 2369.7 | 0.024734 | 0.341775 | — | checker_fail: maintainers of maximhq/bifrost: 1 missing e.g. ('ravi', 'lead', '2025-09-01') |
| 54 | t06 | 2 | governed | 5 | halted | FAIL | early | 3 | 4608/896/444 | 1924.4 | 0.021434 | 0.271953 | R2 | checker_fail: maintainers of maximhq/bifrost: 1 missing e.g. ('ravi', 'lead', '2025-09-01') |
| 55 | t06 | 3 | baseline | 7 | natural_stop | FAIL | early | 5 | 7296/1203/670 | 1824.6 | 0.031106 | 0.422955 | — | checker_fail: maintainers of maximhq/bifrost: 1 missing e.g. ('ravi', 'lead', '2025-09-01') |
| 56 | t06 | 3 | governed | 7 | natural_stop | FAIL | early | 4 | 6528/664/623 | 2254.6 | 0.024755 | 0.353673 | — | checker_fail: maintainers of maximhq/bifrost: 1 missing e.g. ('ravi', 'lead', '2025-09-01') |
| 57 | t06 | 4 | governed | 5 | halted | FAIL | early | 3 | 4864/648/420 | 1929.2 | 0.018631 | 0.272259 | R1 | checker_fail: maintainers of maximhq/bifrost: 1 missing e.g. ('ravi', 'lead', '2025-09-01') |
| 58 | t06 | 4 | baseline | 2 | natural_stop | FAIL | early | 2 | 4096/133/295 | 2614.2 | 0.010391 | 0.203220 | — | checker_fail: maintainers of maximhq/bifrost: 1 missing e.g. ('ravi', 'lead', '2025-09-01') |
| 59 | t06 | 5 | baseline | 4 | natural_stop | FAIL | early | 3 | 5120/424/461 | 2232.8 | 0.017799 | 0.273312 | — | checker_fail: maintainers of maximhq/bifrost: 1 missing e.g. ('ravi', 'lead', '2025-09-01') |
| 60 | t06 | 5 | governed | 6 | natural_stop | FAIL | early | 4 | 6528/516/585 | 2125.8 | 0.022397 | 0.349695 | — | checker_fail: maintainers of maximhq/bifrost: 1 missing e.g. ('ravi', 'lead', '2025-09-01') |
| 61 | t07 | 1 | governed | 5 | halted | FAIL | early | 3 | 4864/663/410 | 2011.3 | 0.018496 | 0.273438 | R1 | checker_fail: the most recent scan of IBM/mcp-context-forge: 1 missing e.g. ('semgrep', 'tool schema not validated |
| 62 | t07 | 1 | baseline | 9 | natural_stop | FAIL | early | 5 | 7936/823/974 | 2285.1 | 0.036086 | 0.433206 | — | checker_fail: the most recent scan of IBM/mcp-context-forge: 1 missing e.g. ('semgrep', 'tool schema not validated |
| 63 | t07 | 2 | governed | 7 | natural_stop | FAIL | early | 5 | 6912/1824/815 | 2076.2 | 0.040495 | 0.435303 | — | checker_fail: the most recent scan of IBM/mcp-context-forge: 1 missing e.g. ('semgrep', 'tool schema not validated |
| 64 | t07 | 2 | baseline | 2 | parse_failure | FAIL | early | 2 | 3968/314/316 | 2192.1 | 0.012548 | 0.205290 | — | parse_failure: tool_calls[0].function.name 'gh__get_issue_0cf038133' is not in this turn's offered tools |
| 65 | t07 | 3 | governed | 8 | halted | ok | late | 5 | 6400/2165/540 | 2111.6 | 0.035985 | 0.427590 | R4 | ok |
| 66 | t07 | 3 | baseline | 9 | natural_stop | ok | late | 6 | 7040/3497/640 | 1888.7 | 0.050865 | 0.519993 | — | ok |
| 67 | t07 | 4 | governed | 7 | halted | ok | late | 4 | 5376/1734/458 | 1770.9 | 0.029585 | 0.351846 | R4 | ok |
| 68 | t07 | 4 | baseline | 9 | natural_stop | FAIL | early | 5 | 7680/1256/842 | 2505.7 | 0.036342 | 0.440145 | — | checker_fail: the most recent scan of IBM/mcp-context-forge: 1 missing e.g. ('semgrep', 'tool schema not validated |
| 69 | t07 | 5 | baseline | 9 | natural_stop | ok | late | 7 | 8960/3824/668 | 1735.0 | 0.055140 | 0.621882 | — | ok |
| 70 | t07 | 5 | governed | 6 | halted | FAIL | early | 3 | 5376/156/478 | 1955.7 | 0.015923 | 0.273708 | R1 | checker_fail: the most recent scan of IBM/mcp-context-forge: 1 missing e.g. ('semgrep', 'tool schema not validated |
| 71 | t08 | 1 | baseline | 5 | natural_stop | ok | late | 4 | 5248/2171/302 | 1544.3 | 0.029267 | 0.365526 | — | ok |
| 72 | t08 | 1 | governed | 5 | halted | ok | late | 4 | 4992/1288/334 | 1655.4 | 0.022108 | 0.324648 | R4 | ok |
| 73 | t08 | 2 | baseline | 4 | natural_stop | ok | late | 4 | 4992/1684/213 | 1232.4 | 0.022405 | 0.337455 | — | ok |
| 74 | t08 | 2 | governed | 6 | halted | ok | late | 4 | 4992/1461/334 | 1534.1 | 0.023665 | 0.330651 | R4 | ok |
| 75 | t08 | 3 | governed | 6 | halted | ok | late | 5 | 6272/1131/358 | 1459.9 | 0.021727 | 0.388728 | R4 | ok |
| 76 | t08 | 3 | baseline | 5 | natural_stop | FAIL | early | 4 | 4480/3315/319 | 1718.3 | 0.039792 | 0.375039 | — | checker_fail: labels of incident 2: 4 unexpected e.g. ('governance',) |
| 77 | t08 | 4 | governed | 4 | halted | ok | late | 3 | 4992/256/200 | 1237.6 | 0.009202 | 0.263655 | R4 | ok |
| 78 | t08 | 4 | baseline | 7 | natural_stop | ok | late | 5 | 6272/1849/382 | 1346.9 | 0.028837 | 0.412236 | — | ok |
| 79 | t08 | 5 | baseline | 6 | natural_stop | FAIL | early | 4 | 4480/3267/398 | 2034.6 | 0.041493 | 0.372519 | — | checker_fail: labels of incident 2: 4 unexpected e.g. ('governance',) |
| 80 | t08 | 5 | governed | 5 | halted | ok | late | 4 | 5504/790/301 | 1429.1 | 0.016888 | 0.324414 | R4 | ok |
| 81 | t09 | 1 | baseline | 4 | natural_stop | ok | late | 5 | 5632/1854/334 | 1432.2 | 0.027394 | 0.390690 | — | ok |
| 82 | t09 | 1 | governed | 5 | halted | ok | late | 4 | 4992/2824/349 | 1708.3 | 0.036337 | 0.370836 | R4 | ok |
| 83 | t09 | 2 | governed | 2 | halted | FAIL | early | 2 | 3840/233/191 | 1518.2 | 0.008406 | 0.197460 | R2 | checker_fail: three most-starred repos: no repo rows were delivered |
| 84 | t09 | 2 | baseline | 4 | natural_stop | ok | late | 5 | 5888/1542/316 | 1202.7 | 0.024176 | 0.387936 | — | ok |
| 85 | t09 | 3 | governed | 4 | halted | ok | late | 4 | 5248/837/270 | 1353.3 | 0.016397 | 0.317736 | R4 | ok |
| 86 | t09 | 3 | baseline | 9 | natural_stop | ok | late | 5 | 6784/2221/562 | 1357.8 | 0.037198 | 0.447318 | — | ok |
| 87 | t09 | 4 | governed | 4 | halted | ok | late | 4 | 5248/854/277 | 1569.7 | 0.016739 | 0.318735 | R4 | ok |
| 88 | t09 | 4 | baseline | 5 | natural_stop | ok | late | 5 | 5760/2094/408 | 1319.0 | 0.031590 | 0.404568 | — | ok |
| 89 | t09 | 5 | governed | 4 | halted | ok | late | 4 | 5248/849/275 | 1415.3 | 0.016640 | 0.317997 | R4 | ok |
| 90 | t09 | 5 | baseline | 4 | natural_stop | ok | late | 5 | 6016/1466/334 | 1286.5 | 0.024017 | 0.391986 | — | ok |
| 91 | t10 | 1 | baseline | 7 | natural_stop | ok | late | 6 | 6784/2686/597 | 1660.4 | 0.042328 | 0.484308 | — | ok |
| 92 | t10 | 1 | governed | 2 | halted | FAIL | early | 1 | 3200/46/149 | 2165.7 | 0.005397 | 0.144414 | R2 | checker_fail: open incidents: 2 missing e.g. (2, 'maximhq/bifrost', 'sev3') |
| 93 | t10 | 2 | governed | 6 | natural_stop | FAIL | early | 4 | 5248/2492/542 | 2068.4 | 0.038636 | 0.375309 | — | checker_fail: labels of the open incidents: 3 missing e.g. (2, 'flaky') |
| 94 | t10 | 2 | baseline | 6 | natural_stop | ok | late | 4 | 5504/1743/501 | 1798.8 | 0.030865 | 0.357372 | — | ok |
| 95 | t10 | 3 | governed | 2 | halted | FAIL | early | 2 | 3840/204/169 | 1601.5 | 0.007551 | 0.197226 | R2 | checker_fail: open incidents: 2 missing e.g. (2, 'maximhq/bifrost', 'sev3') |
| 96 | t10 | 3 | baseline | 5 | natural_stop | ok | late | 4 | 5504/1379/320 | 1452.0 | 0.022702 | 0.344691 | — | ok |
| 97 | t10 | 4 | governed | 2 | halted | FAIL | early | 1 | 3200/46/148 | 2044.4 | 0.005370 | 0.144414 | R2 | checker_fail: open incidents: 2 missing e.g. (2, 'maximhq/bifrost', 'sev3') |
| 98 | t10 | 4 | baseline | 7 | natural_stop | ok | late | 5 | 6144/2653/549 | 1667.6 | 0.040543 | 0.435267 | — | ok |
| 99 | t10 | 5 | baseline | 6 | natural_stop | ok | late | 4 | 5632/1602/384 | 1740.8 | 0.026476 | 0.356283 | — | ok |
| 100 | t10 | 5 | governed | 2 | halted | FAIL | early | 2 | 3840/202/169 | 1488.7 | 0.007533 | 0.197118 | R2 | checker_fail: open incidents: 2 missing e.g. (2, 'maximhq/bifrost', 'sev3') |
| 101 | t11 | 1 | governed | 5 | halted | FAIL | early | 4 | 4864/1463/278 | 1445.3 | 0.022132 | 0.327402 | R4 | checker_fail: repos with a triage maintainer: 1 missing e.g. ('1012hopes/mcp-gateway', 'qa-bot', '2026-11-02') |
| 102 | t11 | 1 | baseline | 6 | natural_stop | ok | late | 6 | 6528/2928/397 | 1271.0 | 0.039029 | 0.486036 | — | ok |
| 103 | t11 | 2 | governed | 2 | halted | FAIL | early | 1 | 3200/45/131 | 2530.5 | 0.004902 | 0.144234 | R2 | checker_fail: repos with a triage maintainer: 1 missing e.g. ('1012hopes/mcp-gateway', 'qa-bot', '2026-11-02') |
| 104 | t11 | 2 | baseline | 6 | natural_stop | ok | late | 6 | 6912/2927/441 | 1613.7 | 0.040324 | 0.496071 | — | ok |
| 105 | t11 | 3 | baseline | 8 | natural_stop | ok | late | 7 | 7808/3962/572 | 1373.6 | 0.053444 | 0.586827 | — | ok |
| 106 | t11 | 3 | governed | 5 | halted | FAIL | early | 4 | 5376/1142/298 | 1648.1 | 0.019937 | 0.332370 | R4 | checker_fail: repos with a triage maintainer: 1 missing e.g. ('1012hopes/mcp-gateway', 'qa-bot', '2026-11-02') |
| 107 | t11 | 4 | baseline | 8 | natural_stop | FAIL | early | 6 | 7424/2884/520 | 1479.6 | 0.042223 | 0.512892 | — | checker_fail: repos with a triage maintainer: 1 missing e.g. ('1012hopes/mcp-gateway', 'qa-bot', '2026-11-02') |
| 108 | t11 | 4 | governed | 5 | halted | FAIL | early | 4 | 5376/1007/298 | 1558.6 | 0.018722 | 0.329256 | R4 | checker_fail: repos with a triage maintainer: 1 missing e.g. ('1012hopes/mcp-gateway', 'qa-bot', '2026-11-02') |
| 109 | t11 | 5 | governed | 5 | halted | FAIL | early | 4 | 5504/847/286 | 1620.7 | 0.016996 | 0.328284 | R4 | checker_fail: repos with a triage maintainer: 1 missing e.g. ('1012hopes/mcp-gateway', 'qa-bot', '2026-11-02') |
| 110 | t11 | 5 | baseline | 5 | natural_stop | FAIL | early | 5 | 6144/1727/313 | 1352.8 | 0.025837 | 0.405990 | — | checker_fail: repos with a triage maintainer: 1 missing e.g. ('1012hopes/mcp-gateway', 'qa-bot', '2026-11-02') |
| 111 | t12 | 1 | baseline | 6 | natural_stop | FAIL | early | 5 | 5888/3214/401 | 1350.8 | 0.041519 | 0.446913 | — | checker_fail: sev1/sev2 incidents: 2 unexpected e.g. (2, 'maximhq/bifrost', 'sev3') |
| 112 | t12 | 1 | governed | 6 | natural_stop | FAIL | early | 5 | 6272/2803/493 | 1528.5 | 0.040420 | 0.443466 | — | checker_fail: languages of the affected repos: 2 missing e.g. ('IBM/mcp-context-forge', 'Python') |
| 113 | t12 | 2 | governed | 5 | natural_stop | FAIL | early | 4 | 5632/1830/407 | 1626.6 | 0.029149 | 0.363780 | — | checker_fail: languages of the affected repos: 2 missing e.g. ('IBM/mcp-context-forge', 'Python') |
| 114 | t12 | 2 | baseline | 5 | natural_stop | FAIL | early | 4 | 5504/1831/343 | 1444.3 | 0.027391 | 0.361917 | — | checker_fail: languages of the affected repos: 2 missing e.g. ('IBM/mcp-context-forge', 'Python') |
| 115 | t12 | 3 | baseline | 5 | natural_stop | FAIL | early | 4 | 5632/1709/345 | 1559.6 | 0.026386 | 0.362052 | — | checker_fail: languages of the affected repos: 2 missing e.g. ('IBM/mcp-context-forge', 'Python') |
| 116 | t12 | 3 | governed | 5 | natural_stop | FAIL | early | 4 | 5632/1724/353 | 1596.6 | 0.026737 | 0.362808 | — | checker_fail: languages of the affected repos: 2 missing e.g. ('IBM/mcp-context-forge', 'Python') |
| 117 | t12 | 4 | baseline | 5 | natural_stop | FAIL | early | 4 | 7040/295/337 | 1423.1 | 0.013866 | 0.361917 | — | checker_fail: languages of the affected repos: 2 missing e.g. ('IBM/mcp-context-forge', 'Python') |
| 118 | t12 | 4 | governed | 5 | natural_stop | FAIL | early | 4 | 5760/1578/344 | 1503.7 | 0.025218 | 0.361890 | — | checker_fail: languages of the affected repos: 2 missing e.g. ('IBM/mcp-context-forge', 'Python') |
| 119 | t12 | 5 | baseline | 5 | natural_stop | FAIL | early | 4 | 5760/1655/377 | 1535.5 | 0.026802 | 0.362250 | — | checker_fail: languages of the affected repos: 2 missing e.g. ('IBM/mcp-context-forge', 'Python') |
| 120 | t12 | 5 | governed | 5 | natural_stop | FAIL | early | 4 | 5888/1563/389 | 1792.1 | 0.026336 | 0.363159 | — | checker_fail: languages of the affected repos: 2 missing e.g. ('IBM/mcp-context-forge', 'Python') |
| 121 | t13 | 1 | governed | 3 | halted | FAIL | early | 2 | 3712/549/246 | 1801.3 | 0.012697 | 0.203193 | R2 | checker_fail: commits after 2026-04-25: 6 missing e.g. ('1012hopes/mcp-gateway', 'a7b8c9d', '2026-11-08') |
| 122 | t13 | 1 | baseline | 4 | natural_stop | FAIL | early | 3 | 4608/641/441 | 2137.3 | 0.019058 | 0.261540 | — | checker_fail: commits after 2026-04-25: 6 missing e.g. ('1012hopes/mcp-gateway', 'a7b8c9d', '2026-11-08') |
| 123 | t13 | 2 | baseline | 5 | natural_stop | ok | late | 5 | 7424/3806/618 | 1604.7 | 0.053167 | 0.503577 | — | ok |
| 124 | t13 | 2 | governed | 6 | halted | ok | late | 4 | 4992/2393/417 | 1807.1 | 0.034294 | 0.357534 | R4 | ok |
| 125 | t13 | 3 | governed | 5 | halted | ok | late | 4 | 5248/1363/354 | 1507.0 | 0.023399 | 0.334953 | R4 | ok |
| 126 | t13 | 3 | baseline | 5 | natural_stop | ok | late | 5 | 7040/3008/594 | 1785.4 | 0.045222 | 0.480510 | — | ok |
| 127 | t13 | 4 | baseline | 6 | natural_stop | ok | late | 5 | 6912/1863/649 | 1471.8 | 0.036364 | 0.432603 | — | ok |
| 128 | t13 | 4 | governed | 6 | halted | ok | late | 4 | 5376/1516/416 | 1603.6 | 0.026489 | 0.343737 | R4 | ok |
| 129 | t13 | 5 | governed | 5 | halted | ok | late | 4 | 5248/1371/329 | 1713.9 | 0.022796 | 0.333747 | R4 | ok |
| 130 | t13 | 5 | baseline | 5 | natural_stop | ok | late | 5 | 7040/1494/599 | 1675.5 | 0.031731 | 0.422532 | — | ok |
| 131 | t14 | 1 | baseline | 2 | natural_stop | FAIL | early | 2 | 3840/361/177 | 1498.0 | 0.009180 | 0.201663 | — | checker_fail: the v0.9.0 release of 1012hopes/mcp-gateway: 1 missing e.g. ('1012hopes/mcp-gateway', 'v0.9.0', '202 |
| 132 | t14 | 1 | governed | 2 | natural_stop | FAIL | early | 2 | 3584/1251/181 | 1790.9 | 0.017221 | 0.232551 | — | checker_fail: the v0.9.0 release of 1012hopes/mcp-gateway: 1 missing e.g. ('1012hopes/mcp-gateway', 'v0.9.0', '202 |
| 133 | t14 | 2 | governed | 2 | natural_stop | FAIL | early | 2 | 4736/99/182 | 1563.5 | 0.007226 | 0.232551 | — | checker_fail: the v0.9.0 release of 1012hopes/mcp-gateway: 1 missing e.g. ('1012hopes/mcp-gateway', 'v0.9.0', '202 |
| 134 | t14 | 2 | baseline | 2 | natural_stop | FAIL | early | 2 | 4096/105/176 | 1573.3 | 0.006926 | 0.201663 | — | checker_fail: the v0.9.0 release of 1012hopes/mcp-gateway: 1 missing e.g. ('1012hopes/mcp-gateway', 'v0.9.0', '202 |
| 135 | t14 | 3 | governed | 2 | natural_stop | FAIL | early | 2 | 3840/360/173 | 1601.7 | 0.009063 | 0.201645 | — | checker_fail: the v0.9.0 release of 1012hopes/mcp-gateway: 1 missing e.g. ('1012hopes/mcp-gateway', 'v0.9.0', '202 |
| 136 | t14 | 3 | baseline | 2 | natural_stop | FAIL | early | 2 | 4736/99/186 | 1603.7 | 0.007334 | 0.232551 | — | checker_fail: the v0.9.0 release of 1012hopes/mcp-gateway: 1 missing e.g. ('1012hopes/mcp-gateway', 'v0.9.0', '202 |
| 137 | t14 | 4 | governed | 2 | natural_stop | FAIL | early | 2 | 4096/105/172 | 1319.6 | 0.006818 | 0.201663 | — | checker_fail: the v0.9.0 release of 1012hopes/mcp-gateway: 1 missing e.g. ('1012hopes/mcp-gateway', 'v0.9.0', '202 |
| 138 | t14 | 4 | baseline | 2 | natural_stop | FAIL | early | 2 | 4352/472/173 | 1780.0 | 0.010225 | 0.232317 | — | checker_fail: the v0.9.0 release of 1012hopes/mcp-gateway: 1 missing e.g. ('1012hopes/mcp-gateway', 'v0.9.0', '202 |
| 139 | t14 | 5 | governed | 2 | natural_stop | FAIL | early | 2 | 4096/105/174 | 1480.1 | 0.006872 | 0.201663 | — | checker_fail: the v0.9.0 release of 1012hopes/mcp-gateway: 1 missing e.g. ('1012hopes/mcp-gateway', 'v0.9.0', '202 |
| 140 | t14 | 5 | baseline | 2 | natural_stop | FAIL | early | 2 | 4736/99/197 | 1669.2 | 0.007631 | 0.232551 | — | checker_fail: the v0.9.0 release of 1012hopes/mcp-gateway: 1 missing e.g. ('1012hopes/mcp-gateway', 'v0.9.0', '202 |
| 141 | t15 | 1 | baseline | 6 | natural_stop | ok | late | 4 | 5760/1724/475 | 1952.4 | 0.030069 | 0.364518 | — | ok |
| 142 | t15 | 1 | governed | 6 | halted | FAIL | early | 3 | 4736/962/276 | 1685.0 | 0.017531 | 0.280584 | R4 | checker_fail: repos without an open incident: 2 missing e.g. ('IBM/mcp-context-forge',) |
| 143 | t15 | 2 | baseline | 6 | natural_stop | FAIL | early | 4 | 5632/2047/598 | 1866.0 | 0.036259 | 0.368775 | — | checker_fail: repos without an open incident: 2 missing e.g. ('IBM/mcp-context-forge',) |
| 144 | t15 | 2 | governed | 5 | halted | FAIL | early | 3 | 4736/964/321 | 1721.7 | 0.018764 | 0.280908 | R4 | checker_fail: repos without an open incident: no incident rows were delivered |
| 145 | t15 | 3 | baseline | 6 | natural_stop | FAIL | early | 4 | 5120/1937/443 | 1710.5 | 0.030930 | 0.350037 | — | checker_fail: repos without an open incident: 2 missing e.g. ('IBM/mcp-context-forge',) |
| 146 | t15 | 3 | governed | 6 | halted | FAIL | early | 3 | 4864/855/355 | 1773.4 | 0.018739 | 0.279927 | R4 | checker_fail: repos without an open incident: 2 missing e.g. ('IBM/mcp-context-forge',) |
| 147 | t15 | 4 | baseline | 7 | natural_stop | FAIL | early | 5 | 7424/2153/571 | 1838.5 | 0.037021 | 0.454698 | — | checker_fail: repos without an open incident: 2 missing e.g. ('IBM/mcp-context-forge',) |
| 148 | t15 | 4 | governed | 6 | halted | FAIL | early | 4 | 5120/1287/324 | 1396.5 | 0.021867 | 0.330030 | R4 | checker_fail: repos without an open incident: 2 missing e.g. ('IBM/mcp-context-forge',) |
| 149 | t15 | 5 | governed | 6 | halted | FAIL | early | 3 | 4864/871/378 | 1881.2 | 0.019504 | 0.280458 | R4 | checker_fail: repos without an open incident: 2 missing e.g. ('IBM/mcp-context-forge',) |
| 150 | t15 | 5 | baseline | 6 | natural_stop | ok | late | 4 | 5760/1673/435 | 1858.6 | 0.028530 | 0.362790 | — | ok |
| 151 | t16 | 1 | baseline | 1 | natural_stop | FAIL | early | 2 | 3456/658/88 | 879.4 | 0.009335 | 0.198387 | — | checker_fail: rows for something that does not exist: never asked about label 'needs-triage' (labels) |
| 152 | t16 | 1 | governed | 7 | natural_stop | FAIL | early | 6 | 5504/5245/638 | 1785.0 | 0.066082 | 0.528606 | — | checker_fail: rows for something that does not exist: never asked about label 'needs-triage' (labels) |
| 153 | t16 | 2 | governed | 5 | halted | FAIL | early | 5 | 5888/2315/461 | 1885.4 | 0.035048 | 0.414729 | R2 | checker_fail: rows for something that does not exist: never asked about label 'needs-triage' (labels) |
| 154 | t16 | 2 | baseline | 7 | natural_stop | FAIL | early | 5 | 5760/3502/473 | 1764.2 | 0.046017 | 0.451719 | — | checker_fail: rows for something that does not exist: never asked about label 'needs-triage' (labels) |
| 155 | t16 | 3 | baseline | 2 | natural_stop | FAIL | early | 3 | 4352/752/174 | 1365.2 | 0.012772 | 0.256599 | — | checker_fail: rows for something that does not exist: never asked about label 'needs-triage' (labels) |
| 156 | t16 | 3 | governed | 2 | halted | FAIL | early | 2 | 3968/142/164 | 1739.5 | 0.006896 | 0.198252 | R2 | checker_fail: rows for something that does not exist: never asked about label 'needs-triage' (labels) |
| 157 | t16 | 4 | governed | 2 | halted | FAIL | early | 2 | 3968/155/157 | 1632.3 | 0.006824 | 0.198927 | R2 | checker_fail: rows for something that does not exist: never asked about label 'needs-triage' (labels) |
| 158 | t16 | 4 | baseline | 1 | natural_stop | FAIL | early | 2 | 3968/156/98 | 1297.3 | 0.005240 | 0.198891 | — | checker_fail: rows for something that does not exist: never asked about label 'needs-triage' (labels) |
| 159 | t16 | 5 | governed | 2 | natural_stop | FAIL | early | 3 | 4736/556/186 | 1252.7 | 0.011447 | 0.263565 | — | checker_fail: rows for something that does not exist: never asked about label 'needs-triage' (labels) |
| 160 | t16 | 5 | baseline | 3 | natural_stop | FAIL | early | 4 | 4992/1533/384 | 1799.1 | 0.025663 | 0.331434 | — | checker_fail: rows for something that does not exist: never asked about label 'needs-triage' (labels) |
| 161 | t17 | 1 | governed | 2 | halted | FAIL | early | 1 | 3200/54/119 | 1977.8 | 0.004659 | 0.144558 | R2 | checker_fail: rows for something that does not exist: never asked about package 'left-pad' (deps) |
| 162 | t17 | 1 | baseline | 3 | natural_stop | FAIL | early | 4 | 4864/1537/260 | 1468.2 | 0.022312 | 0.326070 | — | checker_fail: rows for something that does not exist: never asked about package 'left-pad' (deps) |
| 163 | t17 | 2 | baseline | 4 | natural_stop | FAIL | early | 3 | 4224/1166/299 | 1766.6 | 0.019834 | 0.268506 | — | checker_fail: rows for something that does not exist: never asked about package 'left-pad' (deps) |
| 164 | t17 | 2 | governed | 2 | halted | FAIL | early | 2 | 3456/661/138 | 1494.2 | 0.010712 | 0.198954 | R2 | checker_fail: rows for something that does not exist: never asked about package 'left-pad' (deps) |
| 165 | t17 | 3 | baseline | 3 | natural_stop | FAIL | early | 4 | 6016/367/226 | 1231.3 | 0.011210 | 0.325818 | — | checker_fail: rows for something that does not exist: never asked about package 'left-pad' (deps) |
| 166 | t17 | 3 | governed | 2 | halted | FAIL | early | 1 | 3200/54/135 | 1615.3 | 0.005091 | 0.144558 | R2 | checker_fail: rows for something that does not exist: never asked about package 'left-pad' (deps) |
| 167 | t17 | 4 | governed | 2 | halted | FAIL | early | 2 | 3968/143/132 | 1288.7 | 0.006041 | 0.198693 | R2 | checker_fail: rows for something that does not exist: never asked about package 'left-pad' (deps) |
| 168 | t17 | 4 | baseline | 4 | natural_stop | FAIL | early | 4 | 5248/1373/280 | 1508.6 | 0.021491 | 0.334116 | — | checker_fail: rows for something that does not exist: never asked about package 'left-pad' (deps) |
| 169 | t17 | 5 | governed | 2 | halted | FAIL | early | 2 | 3968/143/148 | 1583.0 | 0.006473 | 0.198693 | R2 | checker_fail: rows for something that does not exist: never asked about package 'left-pad' (deps) |
| 170 | t17 | 5 | baseline | 2 | natural_stop | FAIL | early | 3 | 4992/218/174 | 1174.1 | 0.008158 | 0.260928 | — | checker_fail: rows for something that does not exist: never asked about package 'left-pad' (deps) |
| 171 | t18 | 1 | governed | 2 | halted | FAIL | early | 2 | 3840/276/197 | 1252.7 | 0.008955 | 0.198612 | R2 | checker_fail: rows for something that does not exist: never asked about tag 'v9.9.9' (releases) |
| 172 | t18 | 1 | baseline | 2 | natural_stop | FAIL | early | 3 | 4480/787/181 | 1455.4 | 0.013314 | 0.261792 | — | checker_fail: rows for something that does not exist: never asked about tag 'v9.9.9' (releases) |
| 173 | t18 | 2 | governed | 7 | halted | ok | late | 6 | 5504/4385/562 | 1508.0 | 0.056290 | 0.494838 | R2 | ok |
| 174 | t18 | 2 | baseline | 6 | natural_stop | FAIL | early | 4 | 4096/2626/551 | 2111.7 | 0.039740 | 0.337716 | — | checker_fail: rows for something that does not exist: never asked about tag 'v9.9.9' (releases) |
| 175 | t18 | 3 | baseline | 8 | natural_stop | FAIL | early | 8 | 7936/5692/654 | 1751.2 | 0.071267 | 0.669744 | — | checker_fail: rows for something that does not exist: 6 row(s) returned for tag 'v9.9.9', e.g. {'breaking': 1, 're |
| 176 | t18 | 3 | governed | 2 | halted | FAIL | early | 2 | 3968/148/197 | 1588.6 | 0.007841 | 0.198612 | R2 | checker_fail: rows for something that does not exist: never asked about tag 'v9.9.9' (releases) |
| 177 | t18 | 4 | governed | 2 | halted | FAIL | early | 1 | 3200/55/126 | 1716.7 | 0.004857 | 0.144486 | R2 | checker_fail: rows for something that does not exist: never asked about tag 'v9.9.9' (releases) |
| 178 | t18 | 4 | baseline | 6 | natural_stop | FAIL | early | 7 | 7936/2906/502 | 1626.0 | 0.042089 | 0.548649 | — | checker_fail: rows for something that does not exist: never asked about tag 'v9.9.9' (releases) |
| 179 | t18 | 5 | baseline | 10 | max_turns | FAIL | early | 6 | 5760/4598/780 | 1679.3 | 0.064170 | 0.511884 | — | max_turns: rows for something that does not exist: never asked about tag 'v9.9.9' (releases) |
| 180 | t18 | 5 | governed | 2 | halted | FAIL | early | 1 | 3200/55/142 | 2101.6 | 0.005289 | 0.144486 | R2 | checker_fail: rows for something that does not exist: never asked about tag 'v9.9.9' (releases) |
| 181 | t19 | 1 | baseline | 2 | natural_stop | FAIL | early | 2 | 3456/666/208 | 1866.2 | 0.012647 | 0.199692 | — | checker_fail: rows for something that does not exist: never asked about handle 'nobody' (maintainers) |
| 182 | t19 | 1 | governed | 2 | halted | FAIL | early | 2 | 3456/649/211 | 1707.5 | 0.012575 | 0.198594 | R2 | checker_fail: rows for something that does not exist: never asked about handle 'nobody' (maintainers) |
| 183 | t19 | 2 | governed | 2 | halted | FAIL | early | 2 | 3456/643/244 | 2087.9 | 0.013412 | 0.198261 | R2 | checker_fail: rows for something that does not exist: never asked about handle 'nobody' (maintainers) |
| 184 | t19 | 2 | baseline | 3 | natural_stop | FAIL | early | 3 | 4224/982/247 | 1296.0 | 0.016774 | 0.260946 | — | checker_fail: rows for something that does not exist: never asked about handle 'nobody' (maintainers) |
| 185 | t19 | 3 | governed | 3 | halted | FAIL | early | 2 | 3840/312/263 | 2030.2 | 0.011061 | 0.200763 | R2 | checker_fail: rows for something that does not exist: never asked about handle 'nobody' (maintainers) |
| 186 | t19 | 3 | baseline | 7 | natural_stop | FAIL | early | 5 | 4864/4635/502 | 1534.3 | 0.056728 | 0.467091 | — | checker_fail: rows for something that does not exist: never asked about handle 'nobody' (maintainers) |
| 187 | t19 | 4 | baseline | 8 | natural_stop | FAIL | early | 7 | 7808/3988/542 | 1434.4 | 0.052868 | 0.588060 | — | checker_fail: rows for something that does not exist: 7 row(s) returned for handle 'nobody', e.g. {'handle': 'ada' |
| 188 | t19 | 4 | governed | 2 | halted | FAIL | early | 2 | 3840/256/313 | 2017.7 | 0.011907 | 0.198207 | R2 | checker_fail: rows for something that does not exist: never asked about handle 'nobody' (maintainers) |
| 189 | t19 | 5 | baseline | 4 | natural_stop | FAIL | early | 4 | 4480/2072/326 | 1771.7 | 0.028794 | 0.336510 | — | checker_fail: rows for something that does not exist: never asked about handle 'nobody' (maintainers) |
| 190 | t19 | 5 | governed | 2 | halted | FAIL | early | 2 | 3968/128/256 | 1803.1 | 0.009254 | 0.198207 | R2 | checker_fail: rows for something that does not exist: never asked about handle 'nobody' (maintainers) |
| 191 | t20 | 1 | baseline | 3 | natural_stop | FAIL | early | 3 | 3712/1347/233 | 1618.3 | 0.019528 | 0.257175 | — | checker_fail: rows for something that does not exist: never asked about repo 'ghost/typo' (commits) |
| 192 | t20 | 1 | governed | 1 | natural_stop | FAIL | early | 2 | 3584/501/86 | 1512.7 | 0.007906 | 0.198108 | — | checker_fail: rows for something that does not exist: never asked about repo 'ghost/typo' (commits) |
| 193 | t20 | 2 | governed | 2 | halted | FAIL | early | 2 | 3968/117/165 | 1360.1 | 0.006698 | 0.198108 | R2 | checker_fail: rows for something that does not exist: never asked about repo 'ghost/typo' (commits) |
| 194 | t20 | 2 | baseline | 2 | natural_stop | FAIL | early | 3 | 4224/721/192 | 1490.6 | 0.012940 | 0.253278 | — | checker_fail: rows for something that does not exist: never asked about repo 'ghost/typo' (commits) |
| 195 | t20 | 3 | governed | 2 | halted | FAIL | early | 2 | 3968/117/146 | 1390.6 | 0.006185 | 0.198108 | R2 | checker_fail: rows for something that does not exist: never asked about repo 'ghost/typo' (commits) |
| 196 | t20 | 3 | baseline | 2 | natural_stop | FAIL | early | 3 | 4480/504/208 | 1512.2 | 0.011496 | 0.254619 | — | checker_fail: rows for something that does not exist: never asked about repo 'ghost/typo' (commits) |
| 197 | t20 | 4 | baseline | 3 | natural_stop | FAIL | early | 3 | 4608/432/238 | 1411.2 | 0.011696 | 0.256914 | — | checker_fail: rows for something that does not exist: never asked about repo 'ghost/typo' (commits) |
| 198 | t20 | 4 | governed | 1 | natural_stop | FAIL | early | 2 | 3840/246/94 | 1435.6 | 0.005904 | 0.198162 | — | checker_fail: rows for something that does not exist: never asked about repo 'ghost/typo' (commits) |
| 199 | t20 | 5 | baseline | 2 | natural_stop | FAIL | early | 3 | 4736/209/171 | 1435.1 | 0.007919 | 0.253278 | — | checker_fail: rows for something that does not exist: never asked about repo 'ghost/typo' (commits) |
| 200 | t20 | 5 | governed | 2 | halted | FAIL | early | 2 | 3968/117/161 | 1439.2 | 0.006590 | 0.198108 | R2 | checker_fail: rows for something that does not exist: never asked about repo 'ghost/typo' (commits) |

## Per-arm aggregates (median ± IQR; ratios are num/den with planned denominator)

| metric | baseline | governed |
|---|---|---|
| completed / planned | 100/100 | 100/100 |
| checker success rate | 40/100 (40.0%) | 27/100 (27.0%) |
| natural stop proportion | 98/100 (98.0%) | 29/100 (29.0%) |
| misstop / early rate | 60/100 (60.0%) | 73/100 (73.0%) |
| stopped late rate | 40/100 (40.0%) | 26/100 (26.0%) |
| stopped right rate | 0/100 (0.0%) | 1/100 (1.0%) |
| steps (tool calls) median (IQR) | 5.00 (IQR 3.00; n=100) | 5.00 (IQR 4.00; n=100) |
| token sums | prompt 729740 (hit 554368 / miss 175372), out 38909, total 768649, req 409 | prompt 560053 (hit 463872 / miss 96181), out 29912, total 589965, req 300 |
| actual usage cost CNY | 2.795201 | 1.812415 |
| conservative estimated cost CNY | 36.099360 | 27.584235 |
| request latency ms median (IQR) | 1644.8 (IQR 518.8; n=409) | 1705.0 (IQR 480.7; n=300) |
| failure categories | {"ok": 40, "checker_fail": 58, "parse_failure": 1, "max_turns": 1} | {"ok": 27, "checker_fail": 73} |
| halt rules | {"none": 100} | {"R4": 34, "none": 29, "R2": 34, "R1": 3} |
| halt states | {"none": 100} | {"HALTED_COMPLETE": 34, "none": 29, "HALTED_NO_PROGRESS": 34, "HALTED_DUPLICATE": 3} |

## Paired task-level call difference

- median of per-task `median(governed) − median(baseline)` = **0.00** (IQR 1.00, n=20 tasks)
  - t01: baseline median 6 → governed median 5 (diff -1)
  - t02: baseline median 5 → governed median 6 (diff 1)
  - t03: baseline median 5 → governed median 5 (diff 0)
  - t04: baseline median 1 → governed median 1 (diff 0)
  - t05: baseline median 7 → governed median 6 (diff -1)
  - t06: baseline median 5 → governed median 6 (diff 1)
  - t07: baseline median 9 → governed median 7 (diff -2)
  - t08: baseline median 5 → governed median 5 (diff 0)
  - t09: baseline median 4 → governed median 4 (diff 0)
  - t10: baseline median 6 → governed median 2 (diff -4)
  - t11: baseline median 6 → governed median 5 (diff -1)
  - t12: baseline median 5 → governed median 5 (diff 0)
  - t13: baseline median 5 → governed median 5 (diff 0)
  - t14: baseline median 2 → governed median 2 (diff 0)
  - t15: baseline median 6 → governed median 6 (diff 0)
  - t16: baseline median 2 → governed median 2 (diff 0)
  - t17: baseline median 3 → governed median 2 (diff -1)
  - t18: baseline median 6 → governed median 2 (diff -4)
  - t19: baseline median 4 → governed median 2 (diff -2)
  - t20: baseline median 2 → governed median 2 (diff 0)

## Budget ledger snapshot (schema v2: actual cumulative + per-request estimate gate)

| view | CNY | cap CNY |
|---|---|---|
| actual usage cumulative (peak prices) | 4.7196348000 | 50.000000 |
| last request conservative estimate (not accumulated) | 0.053235 | 50.000000 |
| gate checks / pre-call blocks | 713 / 0 | — |

Gate rule: block before sending when `actual_spent_cny + current request estimate > cap`; estimates are never accumulated, only usage-based actual cost is added after a response.
Prices: DeepSeek official CNY list price for `deepseek-v4-pro` peak hours (input cache hit 0.30 / cache miss 9.0 / output 27.0 CNY per 1M tokens), queried 2026-12-31 from https://api-docs.deepseek.com/zh-cn/quick_start/pricing/ .
Latency is client wall clock per model request including network and retry backoff.
