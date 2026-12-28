import json
from pathlib import Path
ev = Path('out/迭代59-干净入口与用途标注/evidence')
m = json.loads((ev/'清理清单.json').read_text(encoding='utf-8'))
deleted = m.get('删除') or []
out = {
 '清理时间': '2026-12-26 20:20',
 '保留': [
   {'名称': '双目-20261216Tzuo-20261216Tyou-20261226-165825', '基线mm': 199.274, '双目RMS_px': 0.3123, 'created_at': '2026-12-26 16:58:25',
    '为什么留': '最新一份合成双目，已记成 20261226T164928_L0R2 自己的标定；轨迹页默认选它'},
   {'名称': '双目-20261216Tzuo-20261216Tyou-20261224-223121', '基线mm': 170.470, '双目RMS_px': 1.2958, 'created_at': '2026-12-24 22:31:21',
    '为什么留': '2026-12-24 千分表对照那批会话的绑定标定来源（data/traj_gauge_binding.json），删了它们的真值对照就跑不了'},
 ],
 '删除': {
   '合计': 47,
   '重复的合成双目结果': 42,
   '带剔除记录的合成双目结果(剔除-双目-*)': 5,
   '有备份的': deleted,
   '说明': '42 份是从同一组单目照片(20261216Tzuo / 20261216Tyou 等)反复合成出来的重复结果，只删了 产物/ 里的结果文件夹，没有留单独备份；原始标定照片仍在 数据/runs/ 里，用数据处理页的「合成双目」可随时重算。5 份「剔除-双目」结果只删了 calibration.json，备份在本目录的 zip 里。',
 },
}
(ev/'清理清单.json').write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding='utf-8')
print('ok', len(deleted))
