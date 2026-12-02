# P03 refactoring before-measurements (tree 8d6044fdc, product code = BASE 930f567)

## jscpd: `node web/node_modules/jscpd/run-jscpd.js --threshold 3 --format python <owned>` exit 0

11 files, 10427 lines, 68030 tokens; 10 clones; 116 duplicated lines (1.11%), 730 duplicated tokens (1.07%).

```
 - cp2a.py [66:1 - 72:50] (7 lines, 52 tokens)
   cp2d.py [64:1 - 70:50]
 - cp2a.py [1524:22 - 1530:29] (7 lines, 58 tokens)
   cp2d.py [2301:22 - 2307:29]
 - cp2a.py [1650:62 - 1664:4] (15 lines, 89 tokens)
   cp2d.py [2343:52 - 2357:4]
 - cp2a.py [1715:5 - 1727:6] (13 lines, 79 tokens)
   cp2d.py [2760:5 - 2772:6]
 - cp2a.py [1715:5 - 1727:6] (13 lines, 79 tokens)
   cp2e.py [2080:5 - 2092:6]
 - cp2a.py [1721:9 - 1730:4] (10 lines, 50 tokens)
   cpl10.py [1530:9 - 1539:4]
 - cp2a.py [1730:55 - 1737:29] (8 lines, 58 tokens)
   cp2d.py [2853:62 - 2860:29]
 - cp2a.py [1793:85 - 1805:7] (13 lines, 53 tokens)
   cpdr.py [473:85 - 485:7]
 - cp2d.py [2911:63 - 2926:22] (16 lines, 132 tokens)
   cpl10.py [1584:60 - 1599:22]
 - cp2e.py [2079:93 - 2092:6] (14 lines, 80 tokens)
   cpl10.py [1523:98 - 1536:6]
```

## ruff gate: `uv run ruff check --config tools/ruff-gate.toml <owned>` exit 1

42 findings: E501 26, PLR0913 14, PLR0911 1, PLR0915 1. Per file: cp2a 6, cp2d 10, cp2e 7, cpdr 4, cpl10 4, period_basis 2, valuation_basis 9.

```
src/deploy_workflow/owners/cp2a.py:618:101: E501 Line too long (107 > 100)
src/deploy_workflow/owners/cp2a.py:816:101: E501 Line too long (112 > 100)
src/deploy_workflow/owners/cp2a.py:856:101: E501 Line too long (137 > 100)
src/deploy_workflow/owners/cp2a.py:900:9: PLR0913 Too many arguments in function definition (6 > 5)
src/deploy_workflow/owners/cp2a.py:913:9: PLR0913 Too many arguments in function definition (6 > 5)
src/deploy_workflow/owners/cp2a.py:1373:101: E501 Line too long (112 > 100)
src/deploy_workflow/owners/cp2d.py:180:101: E501 Line too long (105 > 100)
src/deploy_workflow/owners/cp2d.py:497:5: PLR0913 Too many arguments in function definition (6 > 5)
src/deploy_workflow/owners/cp2d.py:612:5: PLR0911 Too many return statements (9 > 6)
src/deploy_workflow/owners/cp2d.py:678:5: PLR0915 Too many statements (54 > 50)
src/deploy_workflow/owners/cp2d.py:859:101: E501 Line too long (104 > 100)
src/deploy_workflow/owners/cp2d.py:1146:5: PLR0913 Too many arguments in function definition (6 > 5)
src/deploy_workflow/owners/cp2d.py:1182:5: PLR0913 Too many arguments in function definition (8 > 5)
src/deploy_workflow/owners/cp2d.py:1526:101: E501 Line too long (107 > 100)
src/deploy_workflow/owners/cp2d.py:1552:101: E501 Line too long (101 > 100)
src/deploy_workflow/owners/cp2d.py:2548:9: PLR0913 Too many arguments in function definition (6 > 5)
src/deploy_workflow/owners/cp2e.py:222:5: PLR0913 Too many arguments in function definition (8 > 5)
src/deploy_workflow/owners/cp2e.py:1111:5: PLR0913 Too many arguments in function definition (8 > 5)
src/deploy_workflow/owners/cp2e.py:1142:5: PLR0913 Too many arguments in function definition (7 > 5)
src/deploy_workflow/owners/cp2e.py:1186:5: PLR0913 Too many arguments in function definition (6 > 5)
src/deploy_workflow/owners/cp2e.py:1396:101: E501 Line too long (101 > 100)
src/deploy_workflow/owners/cp2e.py:2016:101: E501 Line too long (102 > 100)
src/deploy_workflow/owners/cp2e.py:2095:101: E501 Line too long (102 > 100)
src/deploy_workflow/owners/cpdr.py:8:101: E501 Line too long (139 > 100)
src/deploy_workflow/owners/cpdr.py:123:101: E501 Line too long (101 > 100)
src/deploy_workflow/owners/cpdr.py:169:101: E501 Line too long (121 > 100)
src/deploy_workflow/owners/cpdr.py:222:101: E501 Line too long (101 > 100)
src/deploy_workflow/owners/cpl10.py:83:101: E501 Line too long (101 > 100)
src/deploy_workflow/owners/cpl10.py:163:101: E501 Line too long (104 > 100)
src/deploy_workflow/owners/cpl10.py:1012:101: E501 Line too long (104 > 100)
src/deploy_workflow/owners/cpl10.py:1164:101: E501 Line too long (101 > 100)
src/deploy_workflow/owners/period_basis.py:96:5: PLR0913 Too many arguments in function definition (6 > 5)
src/deploy_workflow/owners/period_basis.py:208:101: E501 Line too long (101 > 100)
src/deploy_workflow/owners/valuation_basis.py:24:101: E501 Line too long (104 > 100)
src/deploy_workflow/owners/valuation_basis.py:171:101: E501 Line too long (101 > 100)
src/deploy_workflow/owners/valuation_basis.py:179:101: E501 Line too long (115 > 100)
src/deploy_workflow/owners/valuation_basis.py:188:5: PLR0913 Too many arguments in function definition (6 > 5)
src/deploy_workflow/owners/valuation_basis.py:224:5: PLR0913 Too many arguments in function definition (6 > 5)
src/deploy_workflow/owners/valuation_basis.py:239:101: E501 Line too long (121 > 100)
src/deploy_workflow/owners/valuation_basis.py:242:101: E501 Line too long (125 > 100)
src/deploy_workflow/owners/valuation_basis.py:274:101: E501 Line too long (110 > 100)
src/deploy_workflow/owners/valuation_basis.py:308:5: PLR0913 Too many arguments in function definition (6 > 5)
```

## imports: `uv run python tools/quality_gate.py --checks imports` exit 0 (0 findings)
