# -*- coding: utf-8 -*-
"""诊断脚本（迭代08 · 只读，不改任何东西）
定位「好答案术语项全挂」到底是代码错还是用例错。
用法：.venv/Scripts/python.exe out/迭代08-自检失败项修复/evidence/diag_术语.py
"""
import importlib.util
import sys

APP = r'D:/deepseek harness/DIC课设工作台/app'
TESTS = r'D:/deepseek harness/DIC课设工作台/scripts/test_learn.py'
sys.path.insert(0, APP)
import learn  # noqa: E402

spec = importlib.util.spec_from_file_location('tl', TESTS)
tl = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tl)

for tid, case in (('t17', tl.CASE_GOOD_T17), ('t18', tl.CASE_GOOD_T18), ('t15', tl.CASE_GOOD_T15)):
    card = tl.load_card(tid)
    print('=' * 66)
    print(f'{tid}  term={card.get("term")!r}  en={card.get("en")!r}')
    print(f'  term_keys(term)   = {learn.term_keys(card.get("term") or "")}')
    print(f'  extract_en(en)    = {learn.extract_en(card.get("en") or "")}')
    print(f'  extract_symbols(formula) = {learn.extract_symbols(card.get("formula") or "")}')
    print(f'  extract_code_ids(code)   = {learn.extract_code_ids(str(card.get("code") or ""))}')
    all_text = ' '.join(case.values())
    print(f'  terminology_of(card, 全部答案) = {learn.terminology_of(card, all_text)}')
    print(f'  答案里的英文 = {learn.extract_en(all_text)}')
    print(f'  答案里的符号 = {learn.extract_symbols(all_text)}')
    res = learn.score(card, case)
    print(f'  scores={res["scores"]}')
    print(f'  shortcuts={[s["kind"] for s in res["shortcuts"]]}')
    for c in res['checks']:
        print(f'    {c["name"]}: passed={c["passed"]}  detail={c.get("detail")!r}')
    print(f'  verdict={res["verdict"]!r}')
    print(f'  ---------- 用例原文 ----------')
    for k in ('q1', 'q2', 'q3', 'q4'):
        print(f'  {k}: {case[k]!r}')
