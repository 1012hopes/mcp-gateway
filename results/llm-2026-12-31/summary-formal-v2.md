# Real-LLM experiment summary — tag `formal-v2` (generated)

- Generated: 2026-12-31T07:06:46+00:00
- Preregistration: `results/llm-2026-12-31/PREREGISTRATION.md`
- Arms: baseline = `--no-rules` (empty controller); governed = R1/R2/R3/R4/R6
- Model: `deepseek-v4-pro` @ `https://api.deepseek.com` | thinking=`disabled` | temperature=0.5 | tool_choice=`auto` | max_tokens=1024
- Order seed: 20261231 | repeats=5 | tasks=t01,t02,t03,t04,t05,t06,t07,t08,t09,t10,t11,t12,t13,t14,t15,t16,t17,t18,t19,t20 | planned runs=200 | completed runs=200
- Abort reason: none

## Per-run raw rows

| order | task | rep | arm | steps | end_kind | checker | verdict | model_req | tokens hit/miss/out | latency med ms | actual CNY | est CNY | halt rule | failure |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | t01 | 1 | baseline | 5 | natural_stop | FAIL | early | 4 | 5760/1530/388 | 1851.4 | 0.025974 | 0.357984 | — | checker_fail: unresolved incidents: 2 missing e.g. (2, 'maximhq/bifrost', 'sev3') |
| 2 | t01 | 1 | governed | 6 | halted | ok | late | 3 | 5120/558/320 | 1891.3 | 0.015198 | 0.278865 | R4 | ok |
| 3 | t01 | 2 | baseline | 5 | natural_stop | FAIL | early | 3 | 4352/1572/452 | 2660.2 | 0.027658 | 0.286074 | — | checker_fail: unresolved incidents: 2 unexpected e.g. (1, 'IBM/mcp-context-forge', 'sev2') |
| 4 | t01 | 2 | governed | 5 | natural_stop | FAIL | early | 4 | 5376/2300/449 | 2167.7 | 0.034436 | 0.367578 | — | checker_fail: unresolved incidents: 2 unexpected e.g. (1, 'IBM/mcp-context-forge', 'sev2') |
| 5 | t01 | 3 | governed | 6 | halted | ok | late | 4 | 6528/889/326 | 1725.6 | 0.018761 | 0.363879 | R4 | ok |
| 6 | t01 | 3 | baseline | 4 | natural_stop | FAIL | early | 3 | 5632/207/313 | 1824.8 | 0.012004 | 0.283149 | — | checker_fail: unresolved incidents: 2 unexpected e.g. (1, 'IBM/mcp-context-forge', 'sev2') |
| 7 | t01 | 4 | baseline | 6 | natural_stop | ok | late | 4 | 6016/1504/442 | 1928.5 | 0.027275 | 0.364842 | — | ok |
| 8 | t01 | 4 | governed | 5 | natural_stop | FAIL | early | 4 | 5888/1443/432 | 2054.2 | 0.026417 | 0.360036 | — | checker_fail: unresolved incidents: 2 missing e.g. (2, 'maximhq/bifrost', 'sev3') |
| 9 | t01 | 5 | baseline | 7 | natural_stop | FAIL | early | 5 | 6016/2941/574 | 2237.3 | 0.043772 | 0.446112 | — | checker_fail: unresolved incidents: 2 unexpected e.g. (1, 'IBM/mcp-context-forge', 'sev2') |
| 10 | t01 | 5 | governed | 6 | halted | ok | late | 4 | 5888/1481/368 | 2113.8 | 0.025031 | 0.361368 | R4 | ok |
| 11 | t02 | 1 | governed | 2 | natural_stop | FAIL | early | 2 | 3456/783/150 | 1832.5 | 0.012134 | 0.204093 | — | checker_fail: rows for something that does not exist: never asked about ghost/typo (incidents) |
| 12 | t02 | 1 | baseline | 6 | natural_stop | ok | late | 4 | 5760/1513/406 | 2210.6 | 0.026307 | 0.359478 | — | ok |
| 13 | t02 | 2 | baseline | 8 | natural_stop | ok | late | 5 | 5760/2965/581 | 2027.3 | 0.044100 | 0.434007 | — | ok |
| 14 | t02 | 2 | governed | 6 | natural_stop | ok | late | 4 | 6144/1135/409 | 2157.6 | 0.023101 | 0.359370 | — | ok |
| 15 | t02 | 3 | governed | 6 | natural_stop | ok | late | 4 | 5632/1659/409 | 2122.0 | 0.027664 | 0.359991 | — | ok |
| 16 | t02 | 3 | baseline | 3 | natural_stop | ok | right | 3 | 4608/869/246 | 1770.1 | 0.015845 | 0.272835 | — | ok |
| 17 | t02 | 4 | governed | 3 | natural_stop | ok | right | 3 | 4992/472/248 | 1852.5 | 0.012442 | 0.272367 | — | ok |
| 18 | t02 | 4 | baseline | 8 | natural_stop | ok | late | 5 | 6272/2445/589 | 2162.1 | 0.039790 | 0.433971 | — | ok |
| 19 | t02 | 5 | governed | 8 | natural_stop | ok | late | 5 | 6144/2564/548 | 1892.6 | 0.039715 | 0.433845 | — | ok |
| 20 | t02 | 5 | baseline | 8 | natural_stop | ok | late | 5 | 6144/2594/572 | 2056.1 | 0.040633 | 0.434763 | — | ok |
| 21 | t03 | 1 | governed | 4 | halted | FAIL | early | 3 | 4224/1799/222 | 1848.3 | 0.023452 | 0.301995 | R4 | checker_fail: breaking releases: 4 unexpected e.g. ('1012hopes/mcp-gateway', 'v0.9.0', '2026-11-09') |
| 22 | t03 | 1 | baseline | 5 | natural_stop | ok | late | 5 | 6912/1328/367 | 1641.5 | 0.023935 | 0.416943 | — | ok |
| 23 | t03 | 2 | baseline | 5 | natural_stop | ok | late | 5 | 6400/1438/352 | 1610.5 | 0.024366 | 0.404721 | — | ok |
| 24 | t03 | 2 | governed | 5 | halted | ok | late | 4 | 5504/1055/299 | 1545.1 | 0.019219 | 0.334548 | R4 | ok |
| 25 | t03 | 3 | baseline | 6 | natural_stop | ok | late | 5 | 6144/2118/405 | 1694.5 | 0.031840 | 0.417789 | — | ok |
| 26 | t03 | 3 | governed | 5 | halted | ok | late | 4 | 5120/1452/320 | 1965.3 | 0.023244 | 0.335115 | R4 | ok |
| 27 | t03 | 4 | governed | 1 | natural_stop | FAIL | early | 2 | 3840/173/106 | 1479.4 | 0.005571 | 0.196821 | — | checker_fail: breaking releases: 2 missing e.g. ('IBM/mcp-context-forge', 'v2.4.0', '2026-05-02') |
| 28 | t03 | 4 | baseline | 5 | natural_stop | ok | late | 5 | 6656/1236/353 | 1604.6 | 0.022652 | 0.405990 | — | ok |
| 29 | t03 | 5 | baseline | 5 | natural_stop | ok | late | 5 | 6528/1310/355 | 1514.9 | 0.023333 | 0.405846 | — | ok |
| 30 | t03 | 5 | governed | 1 | natural_stop | FAIL | early | 2 | 3840/153/90 | 1537.2 | 0.004959 | 0.195930 | — | checker_fail: breaking releases: 2 missing e.g. ('IBM/mcp-context-forge', 'v2.4.0', '2026-05-02') |
| 31 | t04 | 1 | governed | 1 | natural_stop | FAIL | early | 2 | 4096/112/206 | 1999.7 | 0.007799 | 0.200538 | — | checker_fail: commits touching 1012hopes/mcp-gateway: 2 missing e.g. ('a7b8c9d', 'kk', '2026-11-08') |
| 32 | t04 | 1 | baseline | 1 | natural_stop | FAIL | early | 2 | 4096/123/203 | 2096.0 | 0.007817 | 0.200781 | — | checker_fail: commits touching 1012hopes/mcp-gateway: 2 missing e.g. ('a7b8c9d', 'kk', '2026-11-08') |
| 33 | t04 | 2 | governed | 1 | natural_stop | FAIL | early | 2 | 4096/112/108 | 1752.0 | 0.005153 | 0.200538 | — | checker_fail: commits touching 1012hopes/mcp-gateway: 2 missing e.g. ('a7b8c9d', 'kk', '2026-11-08') |
| 34 | t04 | 2 | baseline | 2 | natural_stop | FAIL | early | 2 | 4864/100/254 | 2137.8 | 0.009217 | 0.235746 | — | checker_fail: commits touching 1012hopes/mcp-gateway: 2 missing e.g. ('a7b8c9d', 'kk', '2026-11-08') |
| 35 | t04 | 3 | governed | 1 | natural_stop | FAIL | early | 2 | 4096/112/108 | 1573.6 | 0.005153 | 0.200538 | — | checker_fail: commits touching 1012hopes/mcp-gateway: 2 missing e.g. ('a7b8c9d', 'kk', '2026-11-08') |
| 36 | t04 | 3 | baseline | 2 | natural_stop | FAIL | early | 2 | 4352/609/251 | 2613.8 | 0.013564 | 0.235845 | — | checker_fail: commits touching 1012hopes/mcp-gateway: 2 missing e.g. ('a7b8c9d', 'kk', '2026-11-08') |
| 37 | t04 | 4 | baseline | 1 | natural_stop | FAIL | early | 2 | 4096/123/203 | 1949.0 | 0.007817 | 0.200781 | — | checker_fail: commits touching 1012hopes/mcp-gateway: 2 missing e.g. ('a7b8c9d', 'kk', '2026-11-08') |
| 38 | t04 | 4 | governed | 1 | natural_stop | FAIL | early | 2 | 4096/123/203 | 1956.9 | 0.007817 | 0.200781 | — | checker_fail: commits touching 1012hopes/mcp-gateway: 2 missing e.g. ('a7b8c9d', 'kk', '2026-11-08') |
| 39 | t04 | 5 | governed | 2 | natural_stop | FAIL | early | 2 | 4480/470/240 | 2149.4 | 0.012054 | 0.235350 | — | checker_fail: commits touching 1012hopes/mcp-gateway: 2 missing e.g. ('a7b8c9d', 'kk', '2026-11-08') |
| 40 | t04 | 5 | baseline | 1 | natural_stop | FAIL | early | 2 | 4096/112/108 | 1492.2 | 0.005153 | 0.200538 | — | checker_fail: commits touching 1012hopes/mcp-gateway: 2 missing e.g. ('a7b8c9d', 'kk', '2026-11-08') |
| 41 | t05 | 1 | governed | 6 | halted | ok | late | 3 | 4608/1132/329 | 2000.5 | 0.020453 | 0.281214 | R4 | ok |
| 42 | t05 | 1 | baseline | 7 | natural_stop | ok | late | 4 | 6656/1362/467 | 1816.1 | 0.026864 | 0.383571 | — | ok |
| 43 | t05 | 2 | governed | 7 | halted | ok | late | 3 | 4992/1135/379 | 2117.4 | 0.021946 | 0.294273 | R4 | ok |
| 44 | t05 | 2 | baseline | 7 | natural_stop | ok | late | 4 | 6656/1317/454 | 2092.6 | 0.026108 | 0.383094 | — | ok |
| 45 | t05 | 3 | baseline | 7 | natural_stop | ok | late | 4 | 6016/2238/496 | 2153.0 | 0.035339 | 0.391644 | — | ok |
| 46 | t05 | 3 | governed | 7 | halted | ok | late | 4 | 5248/1599/410 | 2029.6 | 0.027035 | 0.344835 | R4 | ok |
| 47 | t05 | 4 | governed | 6 | halted | ok | late | 3 | 4736/1173/324 | 2078.3 | 0.020726 | 0.286470 | R4 | ok |
| 48 | t05 | 4 | baseline | 10 | natural_stop | ok | late | 5 | 5760/4597/658 | 2303.6 | 0.060867 | 0.493911 | — | ok |
| 49 | t05 | 5 | governed | 7 | halted | ok | late | 4 | 5632/1469/413 | 2154.8 | 0.026062 | 0.353502 | R4 | ok |
| 50 | t05 | 5 | baseline | 7 | natural_stop | ok | late | 4 | 5760/2222/462 | 1910.9 | 0.034200 | 0.382752 | — | ok |
| 51 | t06 | 1 | baseline | 5 | natural_stop | FAIL | early | 4 | 5632/1177/542 | 2860.7 | 0.026917 | 0.342279 | — | checker_fail: maintainers of maximhq/bifrost: 1 missing e.g. ('ravi', 'lead', '2025-09-01') |
| 52 | t06 | 1 | governed | 2 | natural_stop | FAIL | early | 2 | 3840/385/318 | 3593.6 | 0.013203 | 0.203130 | — | checker_fail: maintainers of maximhq/bifrost: 1 missing e.g. ('ravi', 'lead', '2025-09-01') |
| 53 | t06 | 2 | baseline | 2 | natural_stop | FAIL | early | 2 | 4096/133/230 | 2538.1 | 0.008636 | 0.203220 | — | checker_fail: maintainers of maximhq/bifrost: 1 missing e.g. ('ravi', 'lead', '2025-09-01') |
| 54 | t06 | 2 | governed | 8 | natural_stop | FAIL | early | 4 | 6144/1182/745 | 3104.0 | 0.032596 | 0.357885 | — | checker_fail: maintainers of maximhq/bifrost: 1 missing e.g. ('ravi', 'lead', '2025-09-01') |
| 55 | t06 | 3 | baseline | 12 | max_turns | FAIL | early | 6 | 8704/2109/779 | 1906.0 | 0.042625 | 0.526050 | — | max_turns: maintainers of maximhq/bifrost: 1 missing e.g. ('ravi', 'lead', '2025-09-01') |
| 56 | t06 | 3 | governed | 6 | natural_stop | FAIL | early | 4 | 6400/559/568 | 2185.1 | 0.022287 | 0.346212 | — | checker_fail: maintainers of maximhq/bifrost: 1 missing e.g. ('ravi', 'lead', '2025-09-01') |
| 57 | t06 | 4 | governed | 3 | natural_stop | FAIL | early | 3 | 4608/775/276 | 2135.2 | 0.015809 | 0.267426 | — | checker_fail: maintainers of maximhq/bifrost: 1 missing e.g. ('ravi', 'lead', '2025-09-01') |
| 58 | t06 | 4 | baseline | 2 | natural_stop | FAIL | early | 2 | 4096/133/266 | 2880.1 | 0.009608 | 0.203220 | — | checker_fail: maintainers of maximhq/bifrost: 1 missing e.g. ('ravi', 'lead', '2025-09-01') |
| 59 | t06 | 5 | baseline | 12 | max_turns | ok | late | 7 | 9472/3262/836 | 2005.9 | 0.054772 | 0.616005 | — | max_turns |
| 60 | t06 | 5 | governed | 4 | natural_stop | FAIL | early | 4 | 5760/881/417 | 2211.2 | 0.020916 | 0.336231 | — | checker_fail: maintainers of maximhq/bifrost: 1 missing e.g. ('ravi', 'lead', '2025-09-01') |
| 61 | t07 | 1 | governed | 6 | natural_stop | FAIL | early | 4 | 5888/1141/730 | 2691.5 | 0.031745 | 0.348309 | — | checker_fail: the most recent scan of IBM/mcp-context-forge: 1 missing e.g. ('semgrep', 'tool schema not validated |
| 62 | t07 | 1 | baseline | 6 | natural_stop | FAIL | early | 4 | 6272/996/635 | 2646.5 | 0.027991 | 0.358344 | — | checker_fail: the most recent scan of IBM/mcp-context-forge: 1 missing e.g. ('semgrep', 'tool schema not validated |
| 63 | t07 | 2 | governed | 10 | natural_stop | FAIL | early | 6 | 8960/1708/1010 | 2230.1 | 0.045330 | 0.524502 | — | checker_fail: the most recent scan of IBM/mcp-context-forge: 1 missing e.g. ('semgrep', 'tool schema not validated |
| 64 | t07 | 2 | baseline | 12 | max_turns | FAIL | early | 5 | 8064/748/845 | 2302.2 | 0.031966 | 0.436185 | — | max_turns: the most recent scan of IBM/mcp-context-forge: 1 missing e.g. ('semgrep', 'tool schema not validated |
| 65 | t07 | 3 | governed | 4 | halted | FAIL | early | 3 | 4608/687/381 | 2291.9 | 0.017852 | 0.265410 | R1 | checker_fail: the most recent scan of IBM/mcp-context-forge: 1 missing e.g. ('semgrep', 'tool schema not validated |
| 66 | t07 | 3 | baseline | 10 | natural_stop | ok | late | 8 | 8576/5441/770 | 1935.8 | 0.072332 | 0.688410 | — | ok |
| 67 | t07 | 4 | governed | 10 | halted | ok | late | 6 | 8192/2480/767 | 2119.6 | 0.045487 | 0.523449 | R4 | ok |
| 68 | t07 | 4 | baseline | 6 | natural_stop | FAIL | early | 4 | 6528/354/624 | 2554.2 | 0.021992 | 0.344556 | — | checker_fail: the most recent scan of IBM/mcp-context-forge: 1 missing e.g. ('semgrep', 'tool schema not validated |
| 69 | t07 | 5 | baseline | 8 | natural_stop | FAIL | early | 5 | 7424/1321/722 | 2345.5 | 0.033610 | 0.433341 | — | checker_fail: the most recent scan of IBM/mcp-context-forge: 1 missing e.g. ('semgrep', 'tool schema not validated |
| 70 | t07 | 5 | governed | 5 | halted | FAIL | early | 3 | 5248/243/451 | 2538.2 | 0.015938 | 0.271467 | R1 | checker_fail: the most recent scan of IBM/mcp-context-forge: 1 missing e.g. ('semgrep', 'tool schema not validated |
| 71 | t08 | 1 | baseline | 5 | natural_stop | ok | late | 5 | 6144/1651/295 | 1725.5 | 0.024667 | 0.400986 | — | ok |
| 72 | t08 | 1 | governed | 6 | halted | ok | late | 4 | 5632/833/340 | 2103.5 | 0.018367 | 0.331137 | R4 | ok |
| 73 | t08 | 2 | baseline | 4 | natural_stop | ok | late | 4 | 5504/1131/202 | 1718.5 | 0.017284 | 0.336150 | — | ok |
| 74 | t08 | 2 | governed | 4 | halted | ok | late | 3 | 4608/648/204 | 1668.7 | 0.012722 | 0.264051 | R4 | ok |
| 75 | t08 | 3 | governed | 4 | halted | ok | late | 3 | 4992/256/200 | 1613.6 | 0.009202 | 0.263655 | R4 | ok |
| 76 | t08 | 3 | baseline | 4 | natural_stop | ok | late | 4 | 5504/1197/224 | 1741.0 | 0.018472 | 0.338742 | — | ok |
| 77 | t08 | 4 | governed | 6 | halted | FAIL | early | 3 | 4352/1510/382 | 2536.9 | 0.025210 | 0.285426 | R4 | checker_fail: labels of incident 2: 4 unexpected e.g. ('governance',) |
| 78 | t08 | 4 | baseline | 6 | natural_stop | ok | late | 5 | 6400/1699/354 | 1801.2 | 0.026769 | 0.412182 | — | ok |
| 79 | t08 | 5 | baseline | 4 | natural_stop | ok | late | 4 | 5504/1191/222 | 1744.7 | 0.018364 | 0.338553 | — | ok |
| 80 | t08 | 5 | governed | 6 | halted | ok | late | 4 | 5504/1446/350 | 2197.9 | 0.024115 | 0.345546 | R4 | ok |
| 81 | t09 | 1 | baseline | 9 | natural_stop | ok | late | 5 | 5888/2972/538 | 1884.6 | 0.043040 | 0.444087 | — | ok |
| 82 | t09 | 1 | governed | 12 | max_turns | FAIL | early | 5 | 6656/2539/672 | 2034.2 | 0.042992 | 0.454563 | — | max_turns: three most-starred repos: no repo rows were delivered |
| 83 | t09 | 2 | governed | 4 | halted | ok | late | 4 | 5248/868/284 | 1579.4 | 0.017054 | 0.318735 | R4 | ok |
| 84 | t09 | 2 | baseline | 9 | natural_stop | ok | late | 5 | 6016/2812/534 | 1957.7 | 0.041531 | 0.444024 | — | ok |
| 85 | t09 | 3 | governed | 4 | halted | ok | late | 4 | 5504/577/268 | 1801.7 | 0.014080 | 0.317700 | R4 | ok |
| 86 | t09 | 3 | baseline | 4 | natural_stop | ok | late | 5 | 6016/1463/332 | 1779.4 | 0.023936 | 0.390285 | — | ok |
| 87 | t09 | 4 | governed | 9 | halted | ok | late | 4 | 5760/1349/470 | 1932.7 | 0.026559 | 0.358767 | R4 | ok |
| 88 | t09 | 4 | baseline | 8 | natural_stop | ok | late | 5 | 6016/2565/500 | 1847.9 | 0.038390 | 0.435060 | — | ok |
| 89 | t09 | 5 | governed | 12 | max_turns | FAIL | early | 3 | 4736/1451/710 | 3107.2 | 0.033650 | 0.297918 | — | max_turns: three most-starred repos: no repo rows were delivered |
| 90 | t09 | 5 | baseline | 4 | natural_stop | ok | late | 5 | 6272/1225/338 | 1815.8 | 0.022033 | 0.390636 | — | ok |
| 91 | t10 | 1 | baseline | 7 | natural_stop | ok | late | 5 | 6144/2079/457 | 1865.9 | 0.032893 | 0.416043 | — | ok |
| 92 | t10 | 1 | governed | 7 | halted | ok | late | 4 | 5504/1006/376 | 1967.0 | 0.020857 | 0.333117 | R4 | ok |
| 93 | t10 | 2 | governed | 6 | halted | ok | late | 3 | 4736/817/324 | 2031.9 | 0.017522 | 0.274374 | R4 | ok |
| 94 | t10 | 2 | baseline | 6 | natural_stop | ok | late | 5 | 6400/2422/425 | 2031.2 | 0.035193 | 0.435654 | — | ok |
| 95 | t10 | 3 | governed | 8 | halted | ok | late | 5 | 6144/1452/444 | 1834.2 | 0.026899 | 0.394848 | R4 | ok |
| 96 | t10 | 3 | baseline | 6 | natural_stop | ok | late | 5 | 6272/1889/501 | 1867.4 | 0.032410 | 0.414225 | — | ok |
| 97 | t10 | 4 | governed | 7 | halted | ok | late | 3 | 4864/1045/354 | 2116.5 | 0.020422 | 0.288270 | R4 | ok |
| 98 | t10 | 4 | baseline | 8 | natural_stop | FAIL | early | 5 | 5376/5719/581 | 2233.2 | 0.068771 | 0.519984 | — | checker_fail: open incidents: 2 unexpected e.g. (1, 'IBM/mcp-context-forge', 'sev2') |
| 99 | t10 | 5 | baseline | 8 | natural_stop | FAIL | early | 6 | 7552/4286/643 | 2244.0 | 0.058201 | 0.561681 | — | checker_fail: open incidents: 2 unexpected e.g. (1, 'IBM/mcp-context-forge', 'sev2') |
| 100 | t10 | 5 | governed | 7 | halted | ok | late | 4 | 5248/1279/411 | 2137.5 | 0.024182 | 0.333225 | R4 | ok |
| 101 | t11 | 1 | governed | 5 | natural_stop | FAIL | early | 5 | 6528/1659/327 | 1914.2 | 0.025718 | 0.414315 | — | checker_fail: repos with a triage maintainer: 1 missing e.g. ('1012hopes/mcp-gateway', 'qa-bot', '2026-11-02') |
| 102 | t11 | 1 | baseline | 5 | natural_stop | FAIL | early | 5 | 6784/1409/329 | 1744.9 | 0.023599 | 0.414513 | — | checker_fail: repos with a triage maintainer: 1 missing e.g. ('1012hopes/mcp-gateway', 'qa-bot', '2026-11-02') |
| 103 | t11 | 2 | governed | 6 | halted | ok | late | 5 | 5888/1959/356 | 1753.8 | 0.029009 | 0.405234 | R4 | ok |
| 104 | t11 | 2 | baseline | 6 | natural_stop | FAIL | early | 5 | 6016/2071/368 | 1532.4 | 0.030380 | 0.413649 | — | checker_fail: repos with a triage maintainer: 1 missing e.g. ('1012hopes/mcp-gateway', 'qa-bot', '2026-11-02') |
| 105 | t11 | 3 | baseline | 6 | natural_stop | ok | late | 6 | 6912/2571/415 | 1778.8 | 0.036418 | 0.486792 | — | ok |
| 106 | t11 | 3 | governed | 6 | halted | ok | late | 5 | 6272/1636/356 | 1577.3 | 0.026218 | 0.407349 | R4 | ok |
| 107 | t11 | 4 | baseline | 5 | natural_stop | FAIL | early | 5 | 6784/1390/325 | 1601.2 | 0.023320 | 0.413694 | — | checker_fail: repos with a triage maintainer: 1 missing e.g. ('1012hopes/mcp-gateway', 'qa-bot', '2026-11-02') |
| 108 | t11 | 4 | governed | 6 | halted | ok | late | 5 | 6528/1676/368 | 1745.7 | 0.026978 | 0.415224 | R4 | ok |
| 109 | t11 | 5 | governed | 6 | halted | ok | late | 5 | 6528/1373/363 | 1903.2 | 0.024116 | 0.406863 | R4 | ok |
| 110 | t11 | 5 | baseline | 5 | natural_stop | FAIL | early | 5 | 6528/1643/324 | 1670.6 | 0.025493 | 0.413622 | — | checker_fail: repos with a triage maintainer: 1 missing e.g. ('1012hopes/mcp-gateway', 'qa-bot', '2026-11-02') |
| 111 | t12 | 1 | baseline | 5 | natural_stop | FAIL | early | 3 | 4224/1689/388 | 2519.3 | 0.026944 | 0.284832 | — | checker_fail: sev1/sev2 incidents: 2 unexpected e.g. (2, 'maximhq/bifrost', 'sev3') |
| 112 | t12 | 1 | governed | 6 | natural_stop | FAIL | early | 5 | 6400/2625/453 | 2217.0 | 0.037776 | 0.441837 | — | checker_fail: languages of the affected repos: 2 missing e.g. ('IBM/mcp-context-forge', 'Python') |
| 113 | t12 | 2 | governed | 5 | natural_stop | FAIL | early | 4 | 6400/1010/378 | 2010.5 | 0.021216 | 0.362142 | — | checker_fail: languages of the affected repos: 2 missing e.g. ('IBM/mcp-context-forge', 'Python') |
| 114 | t12 | 2 | baseline | 5 | natural_stop | FAIL | early | 4 | 5632/1707/341 | 1707.2 | 0.026260 | 0.362538 | — | checker_fail: languages of the affected repos: 2 missing e.g. ('IBM/mcp-context-forge', 'Python') |
| 115 | t12 | 3 | baseline | 5 | natural_stop | FAIL | early | 4 | 7040/295/344 | 1933.4 | 0.014055 | 0.361917 | — | checker_fail: languages of the affected repos: 2 missing e.g. ('IBM/mcp-context-forge', 'Python') |
| 116 | t12 | 3 | governed | 5 | natural_stop | FAIL | early | 4 | 4864/1757/386 | 1976.1 | 0.027694 | 0.341424 | — | checker_fail: languages of the affected repos: 2 missing e.g. ('IBM/mcp-context-forge', 'Python') |
| 117 | t12 | 4 | baseline | 5 | natural_stop | FAIL | early | 4 | 7040/295/343 | 1674.6 | 0.014028 | 0.361917 | — | checker_fail: languages of the affected repos: 2 missing e.g. ('IBM/mcp-context-forge', 'Python') |
| 118 | t12 | 4 | governed | 6 | natural_stop | FAIL | early | 5 | 7808/1129/432 | 1655.5 | 0.024167 | 0.441495 | — | checker_fail: languages of the affected repos: 2 missing e.g. ('IBM/mcp-context-forge', 'Python') |
| 119 | t12 | 5 | baseline | 5 | natural_stop | FAIL | early | 4 | 5760/1599/354 | 2113.4 | 0.025677 | 0.362880 | — | checker_fail: languages of the affected repos: 2 missing e.g. ('IBM/mcp-context-forge', 'Python') |
| 120 | t12 | 5 | governed | 5 | natural_stop | FAIL | early | 4 | 5632/1706/344 | 1760.6 | 0.026332 | 0.362295 | — | checker_fail: languages of the affected repos: 2 missing e.g. ('IBM/mcp-context-forge', 'Python') |
| 121 | t13 | 1 | governed | 6 | halted | ok | late | 4 | 5248/1857/462 | 2255.9 | 0.030761 | 0.348912 | R4 | ok |
| 122 | t13 | 1 | baseline | 5 | natural_stop | ok | late | 5 | 7808/3315/620 | 2234.9 | 0.048917 | 0.502578 | — | ok |
| 123 | t13 | 2 | baseline | 5 | natural_stop | ok | late | 5 | 8576/2529/613 | 1970.6 | 0.041885 | 0.502011 | — | ok |
| 124 | t13 | 2 | governed | 5 | halted | ok | late | 4 | 5248/1345/345 | 1951.9 | 0.022994 | 0.333819 | R4 | ok |
| 125 | t13 | 3 | governed | 9 | halted | FAIL | early | 4 | 4736/3889/657 | 2725.4 | 0.054161 | 0.393930 | R4 | checker_fail: commits after 2026-04-25: 3 missing e.g. ('1012hopes/mcp-gateway', 'a7b8c9d', '2026-11-08'); 2 unexp |
| 126 | t13 | 3 | baseline | 6 | natural_stop | ok | late | 5 | 7040/1698/649 | 2539.7 | 0.034917 | 0.429642 | — | ok |
| 127 | t13 | 4 | baseline | 8 | natural_stop | ok | late | 6 | 8192/3469/806 | 2141.4 | 0.055441 | 0.551016 | — | ok |
| 128 | t13 | 4 | governed | 6 | halted | ok | late | 4 | 5376/1372/381 | 1766.9 | 0.024248 | 0.339147 | R4 | ok |
| 129 | t13 | 5 | governed | 5 | halted | ok | late | 4 | 5248/1383/332 | 2075.9 | 0.022985 | 0.333801 | R4 | ok |
| 130 | t13 | 5 | baseline | 5 | natural_stop | ok | late | 5 | 7040/1457/593 | 1488.3 | 0.031236 | 0.422181 | — | ok |
| 131 | t14 | 1 | baseline | 2 | natural_stop | FAIL | early | 2 | 4480/346/177 | 1995.1 | 0.009237 | 0.232416 | — | checker_fail: the v0.9.0 release of 1012hopes/mcp-gateway: 1 missing e.g. ('1012hopes/mcp-gateway', 'v0.9.0', '202 |
| 132 | t14 | 1 | governed | 2 | natural_stop | FAIL | early | 2 | 4096/105/174 | 2009.9 | 0.006872 | 0.201663 | — | checker_fail: the v0.9.0 release of 1012hopes/mcp-gateway: 1 missing e.g. ('1012hopes/mcp-gateway', 'v0.9.0', '202 |
| 133 | t14 | 2 | governed | 2 | natural_stop | FAIL | early | 2 | 4736/99/186 | 2002.3 | 0.007334 | 0.232551 | — | checker_fail: the v0.9.0 release of 1012hopes/mcp-gateway: 1 missing e.g. ('1012hopes/mcp-gateway', 'v0.9.0', '202 |
| 134 | t14 | 2 | baseline | 2 | natural_stop | FAIL | early | 2 | 4096/105/176 | 1701.3 | 0.006926 | 0.201663 | — | checker_fail: the v0.9.0 release of 1012hopes/mcp-gateway: 1 missing e.g. ('1012hopes/mcp-gateway', 'v0.9.0', '202 |
| 135 | t14 | 3 | governed | 2 | natural_stop | FAIL | early | 2 | 4096/105/174 | 1749.4 | 0.006872 | 0.201663 | — | checker_fail: the v0.9.0 release of 1012hopes/mcp-gateway: 1 missing e.g. ('1012hopes/mcp-gateway', 'v0.9.0', '202 |
| 136 | t14 | 3 | baseline | 2 | natural_stop | FAIL | early | 2 | 3840/364/175 | 1854.1 | 0.009153 | 0.201816 | — | checker_fail: the v0.9.0 release of 1012hopes/mcp-gateway: 1 missing e.g. ('1012hopes/mcp-gateway', 'v0.9.0', '202 |
| 137 | t14 | 4 | governed | 2 | natural_stop | FAIL | early | 2 | 4736/99/195 | 1946.9 | 0.007577 | 0.232551 | — | checker_fail: the v0.9.0 release of 1012hopes/mcp-gateway: 1 missing e.g. ('1012hopes/mcp-gateway', 'v0.9.0', '202 |
| 138 | t14 | 4 | baseline | 2 | natural_stop | FAIL | early | 2 | 4736/99/196 | 1872.7 | 0.007604 | 0.232551 | — | checker_fail: the v0.9.0 release of 1012hopes/mcp-gateway: 1 missing e.g. ('1012hopes/mcp-gateway', 'v0.9.0', '202 |
| 139 | t14 | 5 | governed | 2 | natural_stop | FAIL | early | 2 | 4480/336/163 | 1755.7 | 0.008769 | 0.231885 | — | checker_fail: the v0.9.0 release of 1012hopes/mcp-gateway: 1 missing e.g. ('1012hopes/mcp-gateway', 'v0.9.0', '202 |
| 140 | t14 | 5 | baseline | 2 | natural_stop | FAIL | early | 2 | 4096/105/172 | 2055.2 | 0.006818 | 0.201663 | — | checker_fail: the v0.9.0 release of 1012hopes/mcp-gateway: 1 missing e.g. ('1012hopes/mcp-gateway', 'v0.9.0', '202 |
| 141 | t15 | 1 | baseline | 6 | natural_stop | ok | late | 4 | 5760/1666/470 | 2092.2 | 0.029412 | 0.362637 | — | ok |
| 142 | t15 | 1 | governed | 7 | halted | FAIL | early | 4 | 5504/1962/469 | 2188.2 | 0.031972 | 0.361935 | R4 | checker_fail: repos without an open incident: 2 missing e.g. ('IBM/mcp-context-forge',) |
| 143 | t15 | 2 | baseline | 7 | natural_stop | ok | late | 5 | 7168/2157/557 | 2142.8 | 0.036602 | 0.450756 | — | ok |
| 144 | t15 | 2 | governed | 6 | halted | ok | late | 3 | 4992/726/371 | 2204.3 | 0.018049 | 0.279720 | R4 | ok |
| 145 | t15 | 3 | baseline | 6 | natural_stop | FAIL | early | 4 | 5632/1677/428 | 2148.3 | 0.028339 | 0.358902 | — | checker_fail: repos without an open incident: 2 missing e.g. ('IBM/mcp-context-forge',) |
| 146 | t15 | 3 | governed | 6 | halted | ok | late | 3 | 4864/863/392 | 2384.1 | 0.019810 | 0.279918 | R4 | ok |
| 147 | t15 | 4 | baseline | 6 | natural_stop | FAIL | early | 4 | 5504/1947/502 | 2408.7 | 0.032728 | 0.362493 | — | checker_fail: repos without an open incident: 2 missing e.g. ('IBM/mcp-context-forge',) |
| 148 | t15 | 4 | governed | 6 | halted | ok | late | 3 | 4864/717/363 | 2271.3 | 0.017713 | 0.276084 | R4 | ok |
| 149 | t15 | 5 | governed | 7 | natural_stop | FAIL | early | 5 | 7040/1824/550 | 2194.9 | 0.033378 | 0.437949 | — | checker_fail: repos without an open incident: 2 missing e.g. ('IBM/mcp-context-forge',) |
| 150 | t15 | 5 | baseline | 7 | natural_stop | FAIL | early | 5 | 7808/2063/633 | 2291.4 | 0.038000 | 0.465723 | — | checker_fail: repos without an open incident: 2 missing e.g. ('IBM/mcp-context-forge',) |
| 151 | t16 | 1 | baseline | 10 | max_turns | FAIL | early | 8 | 9984/6489/642 | 1828.7 | 0.078730 | 0.763803 | — | max_turns: rows for something that does not exist: 6 row(s) returned for label 'needs-triage', e.g. {'incident_ |
| 152 | t16 | 1 | governed | 2 | natural_stop | FAIL | early | 3 | 4736/549/188 | 1645.7 | 0.011438 | 0.263268 | — | checker_fail: rows for something that does not exist: never asked about label 'needs-triage' (labels) |
| 153 | t16 | 2 | governed | 2 | natural_stop | FAIL | early | 3 | 4480/759/167 | 1570.0 | 0.012684 | 0.261531 | — | checker_fail: rows for something that does not exist: never asked about label 'needs-triage' (labels) |
| 154 | t16 | 2 | baseline | 2 | natural_stop | FAIL | early | 3 | 4992/247/167 | 1494.7 | 0.008230 | 0.261531 | — | checker_fail: rows for something that does not exist: never asked about label 'needs-triage' (labels) |
| 155 | t16 | 3 | baseline | 10 | max_turns | FAIL | early | 8 | 7808/6412/604 | 1804.8 | 0.076358 | 0.689139 | — | max_turns: rows for something that does not exist: never asked about label 'needs-triage' (labels) |
| 156 | t16 | 3 | governed | 2 | natural_stop | FAIL | early | 3 | 4864/377/167 | 1785.3 | 0.009361 | 0.261585 | — | checker_fail: rows for something that does not exist: never asked about label 'needs-triage' (labels) |
| 157 | t16 | 4 | governed | 2 | natural_stop | FAIL | early | 3 | 4352/744/170 | 1389.8 | 0.012592 | 0.256383 | — | checker_fail: rows for something that does not exist: never asked about label 'needs-triage' (labels) |
| 158 | t16 | 4 | baseline | 4 | parse_failure | FAIL | early | 4 | 5632/874/321 | 1656.9 | 0.018223 | 0.329652 | — | parse_failure: tool_calls[0].function.name 'wiki__list_pages_9a0b5e52' is not in this turn's offered tools |
| 159 | t16 | 5 | governed | 5 | natural_stop | ok | late | 4 | 5632/1489/315 | 1849.8 | 0.023596 | 0.352125 | — | ok |
| 160 | t16 | 5 | baseline | 10 | max_turns | ok | late | 6 | 5888/5150/609 | 1988.7 | 0.064559 | 0.538749 | — | max_turns |
| 161 | t17 | 1 | governed | 4 | natural_stop | FAIL | early | 3 | 5376/222/332 | 2252.8 | 0.012575 | 0.274050 | — | checker_fail: rows for something that does not exist: never asked about package 'left-pad' (deps) |
| 162 | t17 | 1 | baseline | 5 | natural_stop | FAIL | early | 5 | 6016/1979/383 | 1859.2 | 0.029957 | 0.406116 | — | checker_fail: rows for something that does not exist: never asked about package 'left-pad' (deps) |
| 163 | t17 | 2 | baseline | 2 | natural_stop | FAIL | early | 3 | 4992/218/193 | 1842.9 | 0.008671 | 0.260928 | — | checker_fail: rows for something that does not exist: never asked about package 'left-pad' (deps) |
| 164 | t17 | 2 | governed | 3 | natural_stop | FAIL | early | 4 | 6144/239/251 | 1704.3 | 0.010771 | 0.325818 | — | checker_fail: rows for something that does not exist: never asked about package 'left-pad' (deps) |
| 165 | t17 | 3 | baseline | 5 | natural_stop | FAIL | early | 6 | 6784/2298/371 | 1888.5 | 0.032734 | 0.469116 | — | checker_fail: rows for something that does not exist: never asked about package 'left-pad' (deps) |
| 166 | t17 | 3 | governed | 4 | natural_stop | FAIL | early | 3 | 5376/370/305 | 2227.7 | 0.013178 | 0.279846 | — | checker_fail: rows for something that does not exist: never asked about package 'left-pad' (deps) |
| 167 | t17 | 4 | governed | 3 | natural_stop | FAIL | early | 4 | 6144/239/226 | 1312.1 | 0.010096 | 0.325818 | — | checker_fail: rows for something that does not exist: never asked about package 'left-pad' (deps) |
| 168 | t17 | 4 | baseline | 4 | natural_stop | FAIL | early | 4 | 5248/1373/284 | 1746.5 | 0.021599 | 0.333927 | — | checker_fail: rows for something that does not exist: never asked about package 'left-pad' (deps) |
| 169 | t17 | 5 | governed | 3 | natural_stop | FAIL | early | 4 | 6144/239/224 | 1495.7 | 0.010042 | 0.325818 | — | checker_fail: rows for something that does not exist: never asked about package 'left-pad' (deps) |
| 170 | t17 | 5 | baseline | 5 | natural_stop | FAIL | early | 3 | 4608/1163/353 | 2444.2 | 0.021380 | 0.280899 | — | checker_fail: rows for something that does not exist: never asked about package 'left-pad' (deps) |
| 171 | t18 | 1 | governed | 4 | natural_stop | FAIL | early | 3 | 3712/2247/313 | 2652.1 | 0.029788 | 0.283860 | — | checker_fail: rows for something that does not exist: never asked about tag 'v9.9.9' (releases) |
| 172 | t18 | 1 | baseline | 9 | natural_stop | FAIL | early | 6 | 5760/4365/649 | 1860.1 | 0.058536 | 0.503901 | — | checker_fail: rows for something that does not exist: never asked about tag 'v9.9.9' (releases) |
| 173 | t18 | 2 | governed | 10 | max_turns | ok | late | 8 | 8064/6171/986 | 2266.6 | 0.084580 | 0.695664 | — | max_turns |
| 174 | t18 | 2 | baseline | 10 | max_turns | FAIL | early | 6 | 6528/4208/732 | 2286.3 | 0.059594 | 0.529434 | — | max_turns: rows for something that does not exist: never asked about tag 'v9.9.9' (releases) |
| 175 | t18 | 3 | baseline | 10 | max_turns | FAIL | early | 5 | 5120/3102/649 | 2014.7 | 0.046977 | 0.408960 | — | max_turns: rows for something that does not exist: never asked about tag 'v9.9.9' (releases) |
| 176 | t18 | 3 | governed | 8 | natural_stop | FAIL | early | 8 | 9344/4159/626 | 1816.0 | 0.057136 | 0.667251 | — | checker_fail: rows for something that does not exist: 6 row(s) returned for tag 'v9.9.9', e.g. {'breaking': 1, 're |
| 177 | t18 | 4 | governed | 10 | max_turns | FAIL | early | 6 | 5504/4312/642 | 2306.4 | 0.057793 | 0.497124 | — | max_turns: rows for something that does not exist: never asked about tag 'v9.9.9' (releases) |
| 178 | t18 | 4 | baseline | 10 | max_turns | FAIL | early | 4 | 4608/2423/615 | 3305.2 | 0.039794 | 0.353943 | — | max_turns: rows for something that does not exist: never asked about tag 'v9.9.9' (releases) |
| 179 | t18 | 5 | baseline | 6 | natural_stop | FAIL | early | 5 | 6016/1974/652 | 3685.2 | 0.037175 | 0.408807 | — | checker_fail: rows for something that does not exist: never asked about tag 'v9.9.9' (releases) |
| 180 | t18 | 5 | governed | 10 | max_turns | FAIL | early | 7 | 7808/3664/593 | 3238.3 | 0.051329 | 0.583083 | — | max_turns: rows for something that does not exist: never asked about tag 'v9.9.9' (releases) |
| 181 | t19 | 1 | baseline | 9 | natural_stop | FAIL | early | 7 | 7040/5812/753 | 2608.7 | 0.074751 | 0.627552 | — | checker_fail: rows for something that does not exist: 7 row(s) returned for handle 'nobody', e.g. {'handle': 'ada' |
| 182 | t19 | 1 | governed | 3 | natural_stop | FAIL | early | 3 | 4352/851/271 | 2028.2 | 0.016282 | 0.261756 | — | checker_fail: rows for something that does not exist: never asked about handle 'nobody' (maintainers) |
| 183 | t19 | 2 | governed | 7 | natural_stop | FAIL | early | 5 | 5760/3801/566 | 2713.3 | 0.051219 | 0.469737 | — | checker_fail: rows for something that does not exist: never asked about handle 'nobody' (maintainers) |
| 184 | t19 | 2 | baseline | 2 | natural_stop | FAIL | early | 2 | 3840/267/135 | 2009.7 | 0.007200 | 0.199548 | — | checker_fail: rows for something that does not exist: never asked about handle 'nobody' (maintainers) |
| 185 | t19 | 3 | governed | 8 | natural_stop | FAIL | early | 7 | 8192/3794/576 | 1893.8 | 0.052156 | 0.594126 | — | checker_fail: rows for something that does not exist: 7 row(s) returned for handle 'nobody', e.g. {'handle': 'ada' |
| 186 | t19 | 3 | baseline | 4 | natural_stop | FAIL | early | 3 | 4352/1239/323 | 2625.3 | 0.021178 | 0.275067 | — | checker_fail: rows for something that does not exist: never asked about handle 'nobody' (maintainers) |
| 187 | t19 | 4 | baseline | 5 | natural_stop | FAIL | early | 4 | 5248/1241/399 | 2283.3 | 0.023516 | 0.330183 | — | checker_fail: rows for something that does not exist: never asked about handle 'nobody' (maintainers) |
| 188 | t19 | 4 | governed | 4 | natural_stop | FAIL | early | 3 | 4224/1101/292 | 2353.5 | 0.019060 | 0.266310 | — | checker_fail: rows for something that does not exist: never asked about handle 'nobody' (maintainers) |
| 189 | t19 | 5 | baseline | 7 | natural_stop | FAIL | early | 7 | 8448/3020/471 | 1705.9 | 0.042431 | 0.578304 | — | checker_fail: rows for something that does not exist: 7 row(s) returned for handle 'nobody', e.g. {'handle': 'ada' |
| 190 | t19 | 5 | governed | 2 | natural_stop | FAIL | early | 3 | 4480/630/225 | 2195.9 | 0.013089 | 0.258471 | — | checker_fail: rows for something that does not exist: never asked about handle 'nobody' (maintainers) |
| 191 | t20 | 1 | baseline | 2 | natural_stop | FAIL | early | 3 | 4608/393/220 | 1501.2 | 0.010859 | 0.254466 | — | checker_fail: rows for something that does not exist: never asked about repo 'ghost/typo' (commits) |
| 192 | t20 | 1 | governed | 1 | natural_stop | FAIL | early | 2 | 3968/119/100 | 1498.2 | 0.004961 | 0.197820 | — | checker_fail: rows for something that does not exist: never asked about repo 'ghost/typo' (commits) |
| 193 | t20 | 2 | governed | 2 | natural_stop | FAIL | early | 3 | 4608/369/193 | 1777.9 | 0.009914 | 0.254466 | — | checker_fail: rows for something that does not exist: never asked about repo 'ghost/typo' (commits) |
| 194 | t20 | 2 | baseline | 1 | natural_stop | FAIL | early | 2 | 3840/245/86 | 1498.0 | 0.005679 | 0.198162 | — | checker_fail: rows for something that does not exist: never asked about repo 'ghost/typo' (commits) |
| 195 | t20 | 3 | governed | 2 | natural_stop | FAIL | early | 2 | 3456/712/139 | 1895.8 | 0.011198 | 0.200727 | — | checker_fail: rows for something that does not exist: never asked about repo 'ghost/typo' (commits) |
| 196 | t20 | 3 | baseline | 2 | natural_stop | FAIL | early | 3 | 4608/367/198 | 2020.4 | 0.010031 | 0.254304 | — | checker_fail: rows for something that does not exist: never asked about repo 'ghost/typo' (commits) |
| 197 | t20 | 4 | baseline | 2 | natural_stop | FAIL | early | 3 | 4608/373/177 | 1711.9 | 0.009518 | 0.253845 | — | checker_fail: rows for something that does not exist: never asked about repo 'ghost/typo' (commits) |
| 198 | t20 | 4 | governed | 2 | natural_stop | FAIL | early | 3 | 4608/398/206 | 1561.9 | 0.010526 | 0.254628 | — | checker_fail: rows for something that does not exist: never asked about repo 'ghost/typo' (commits) |
| 199 | t20 | 5 | baseline | 1 | natural_stop | FAIL | early | 2 | 3968/103/72 | 1181.0 | 0.004061 | 0.197676 | — | checker_fail: rows for something that does not exist: never asked about repo 'ghost/typo' (commits) |
| 200 | t20 | 5 | governed | 2 | natural_stop | FAIL | early | 2 | 3456/868/159 | 1990.9 | 0.013142 | 0.206136 | — | checker_fail: rows for something that does not exist: never asked about repo 'ghost/typo' (commits) |

## Per-arm aggregates (median ± IQR; ratios are num/den with planned denominator)

| metric | baseline | governed |
|---|---|---|
| completed / planned | 100/100 | 100/100 |
| checker success rate | 40/100 (40.0%) | 40/100 (40.0%) |
| natural stop proportion | 90/100 (90.0%) | 55/100 (55.0%) |
| misstop / early rate | 60/100 (60.0%) | 60/100 (60.0%) |
| stopped late rate | 39/100 (39.0%) | 39/100 (39.0%) |
| stopped right rate | 1/100 (1.0%) | 1/100 (1.0%) |
| steps (tool calls) median (IQR) | 5.00 (IQR 3.00; n=100) | 5.00 (IQR 3.00; n=100) |
| token sums | prompt 777573 (hit 596224 / miss 181349), out 42702, total 820275, req 432 | prompt 659913 (hit 535808 / miss 124105), out 36077, total 695990, req 368 |
| actual usage cost CNY | 2.963962 | 2.251766 |
| conservative estimated cost CNY | 38.325483 | 32.730300 |
| request latency ms median (IQR) | 1967.7 (IQR 613.6; n=432) | 1991.7 (IQR 623.0; n=368) |
| failure categories | {"checker_fail": 52, "ok": 38, "max_turns": 9, "parse_failure": 1} | {"ok": 39, "checker_fail": 56, "max_turns": 5} |
| halt rules | {"none": 100} | {"R4": 38, "none": 60, "R1": 2} |
| halt states | {"none": 100} | {"HALTED_COMPLETE": 38, "none": 60, "HALTED_DUPLICATE": 2} |

## Paired task-level call difference

- median of per-task `median(governed) − median(baseline)` = **0.00** (IQR 1.25, n=20 tasks)
  - t01: baseline median 5 → governed median 6 (diff 1)
  - t02: baseline median 8 → governed median 6 (diff -2)
  - t03: baseline median 5 → governed median 4 (diff -1)
  - t04: baseline median 1 → governed median 1 (diff 0)
  - t05: baseline median 7 → governed median 7 (diff 0)
  - t06: baseline median 5 → governed median 4 (diff -1)
  - t07: baseline median 8 → governed median 6 (diff -2)
  - t08: baseline median 4 → governed median 6 (diff 2)
  - t09: baseline median 8 → governed median 9 (diff 1)
  - t10: baseline median 7 → governed median 7 (diff 0)
  - t11: baseline median 5 → governed median 6 (diff 1)
  - t12: baseline median 5 → governed median 5 (diff 0)
  - t13: baseline median 5 → governed median 6 (diff 1)
  - t14: baseline median 2 → governed median 2 (diff 0)
  - t15: baseline median 6 → governed median 6 (diff 0)
  - t16: baseline median 10 → governed median 2 (diff -8)
  - t17: baseline median 5 → governed median 3 (diff -2)
  - t18: baseline median 10 → governed median 10 (diff 0)
  - t19: baseline median 5 → governed median 4 (diff -1)
  - t20: baseline median 2 → governed median 2 (diff 0)

## Budget ledger snapshot (schema v2: actual cumulative + per-request estimate gate)

| view | CNY | cap CNY |
|---|---|---|
| actual usage cumulative (peak prices) | 9.9353634000 | 50.000000 |
| last request conservative estimate (not accumulated) | 0.061263 | 50.000000 |
| gate checks / pre-call blocks | 1513 / 0 | — |

Gate rule: block before sending when `actual_spent_cny + current request estimate > cap`; estimates are never accumulated, only usage-based actual cost is added after a response.
Prices: DeepSeek official CNY list price for `deepseek-v4-pro` peak hours (input cache hit 0.30 / cache miss 9.0 / output 27.0 CNY per 1M tokens), queried 2026-12-31 from https://api-docs.deepseek.com/zh-cn/quick_start/pricing/ .
Latency is client wall clock per model request including network and retry backoff.
