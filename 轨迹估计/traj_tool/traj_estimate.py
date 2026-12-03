"""traj_estimate.py —— 单标记点双目轨迹估计（命令行，无交互）。

用法：
    py -3.11 traj_estimate.py --run data\\runs\\20261126T172252_L1R2 \\
        --calib calib\\stereo.yml --out traj\\20261126T172252_L1R2

自检（不写交付目录，合成标定只在临时目录里生成）：
    py -3.11 traj_estimate.py --selftest --run data\\runs\\20261126T172252_L1R2

退出码：0 正常 / 2 标定 / 3 输入 / 4 图像 / 5 配置 / 6 输出 / 7 自检未通过。
"""

import argparse
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from trajlib import __version__                      # noqa: E402
from trajlib.config import load_config               # noqa: E402
from trajlib.errors import (                         # noqa: E402
    EXIT_OK, EXIT_OUTPUT, EXIT_SELFTEST, TrajError,
)


def _say(msg):
    try:
        print(msg)
    except UnicodeEncodeError:
        sys.stdout.buffer.write((msg + "\n").encode("utf-8", "replace"))


def build_parser():
    p = argparse.ArgumentParser(
        prog="traj_estimate",
        description="读一对已同步的双目图像序列 + 外部标定，输出单点三维轨迹与质量报告。",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("--run", help="run 目录（含 manifest.jsonl 与 raw/）")
    p.add_argument("--calib", help="标定文件（.yml/.yaml/.xml/.npz）")
    p.add_argument("--out", help="输出目录；默认 <工具目录>/../traj/<session_id>")
    p.add_argument("--config", help="覆盖默认配置的 JSON 文件")
    p.add_argument("--set", action="append", default=[], metavar="k=v",
                   help="临时覆盖单个参数，可重复，如 --set detect.threshold_sigma=4.5")
    p.add_argument("--pair-order", default="LR", choices=["LR", "RL"],
                   help="raw/left 对应相机1（LR，默认）还是相机2（RL）")
    p.add_argument("--t-direction", default=None, choices=["cam1_to_cam2", "cam2_to_cam1"],
                   help="标定文件未声明 T 方向时的显式约定")
    p.add_argument("--allow-synthetic-calib", action="store_true",
                   help="允许使用 synthetic 标定（仅链路自测；输出会隔离到 _SYNTHETIC 子目录）")
    p.add_argument("--write-overlay", action="store_true", help="额外输出逐帧标注图")
    p.add_argument("--selftest", action="store_true", help="运行自检（不产出交付物）")
    p.add_argument("--version", action="version", version=f"traj_estimate {__version__}")
    return p


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        cfg = load_config(args.config, args.set)
    except TrajError as exc:
        _say(_fail(exc))
        return exc.code

    if args.selftest:
        from trajlib.selftest import render, run_selftest
        _say(f"traj_estimate {__version__} 自检开始…")
        ok, checks = run_selftest(args.run, args.config)
        _say(render(checks))
        return EXIT_OK if ok else EXIT_SELFTEST

    if not args.run or not args.calib:
        parser.error("必须提供 --run 与 --calib（或用 --selftest）")

    run_dir = Path(args.run)
    out_dir = Path(args.out) if args.out else (HERE.parent / "traj" / run_dir.name)

    if not args.calib or not Path(args.calib).is_file():
        _say("标定文件不存在：" + str(args.calib))
        _say("期望字段：image_width, image_height, K1, D1, K2, D2, R, T")
        _say("处置：先产出标定文件（MATLAB Camera Calibrator 或 cv2.stereoCalibrate），"
             "再把它传给 --calib。本程序不会用标称焦距或估算基线顶替。")
        return 2

    from trajlib import pipeline

    _say(f"traj_estimate {__version__}  run={run_dir.name}  out={out_dir}")
    try:
        outputs = pipeline.run(
            run_dir, args.calib, out_dir, cfg,
            pair_order=args.pair_order,
            t_direction=args.t_direction,
            allow_synthetic=args.allow_synthetic_calib,
            write_overlay=args.write_overlay,
            log=_say,
        )
    except TrajError as exc:
        _say(_fail(exc))
        return exc.code
    except MemoryError:
        _say("内存不足：图像过大。处置：确认未同时驻留多帧全分辨率图像。")
        return EXIT_OUTPUT

    rows = outputs["rows"]
    ok = [r for r in rows if r.X_m is not None]
    _say(f"    有效帧 {len(ok)}/{len(rows)}，状态：" +
         ", ".join(f"{k}×{v}" for k, v in _count(rows)))
    _say(f"    输出：{outputs['out_dir']}")
    return EXIT_OK


def _count(rows):
    c = {}
    for r in rows:
        c[r.status_str] = c.get(r.status_str, 0) + 1
    return sorted(c.items())


def _fail(exc):
    lines = ["", "【失败】" + exc.message]
    for d in exc.details:
        lines.append("        " + str(d))
    if exc.hint:
        lines.append("  " + exc.hint)
    return "\n".join(lines)


if __name__ == "__main__":
    sys.exit(main())
