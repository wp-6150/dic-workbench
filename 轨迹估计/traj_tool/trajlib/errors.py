"""统一错误类型与退出码。

需求 §4.8：失配即报错，一律非 0 退出并打印具体原因。
需求 §5：报错要说明「改哪个文件 / 哪个参数能继续」，因此每个错误都带 hint。
"""

EXIT_OK = 0
EXIT_CALIB = 2          # 标定文件缺失 / 字段缺失 / 分辨率不符 / 单位与方向无法判定
EXIT_INPUT = 3          # run 目录结构、manifest、哈希、时间戳不通过
EXIT_IMAGE = 4          # 图像解码失败或尺寸与 manifest 不符
EXIT_CONFIG = 5         # 配置文件不存在 / 字段缺失 / 类型错误
EXIT_OUTPUT = 6         # 输出目录不可写
EXIT_SELFTEST = 7       # 自检未达标


class TrajError(Exception):
    """带退出码与处置建议的错误。"""

    def __init__(self, message, code, hint=None, details=None):
        super().__init__(message)
        self.message = message
        self.code = code
        self.hint = hint
        self.details = list(details or [])

    def render(self):
        lines = [self.message]
        for d in self.details:
            lines.append("  - " + str(d))
        if self.hint:
            lines.append("处置：" + self.hint)
        return "\n".join(lines)


class CalibError(TrajError):
    def __init__(self, message, hint=None, details=None):
        super().__init__(message, EXIT_CALIB, hint, details)


class InputError(TrajError):
    def __init__(self, message, hint=None, details=None):
        super().__init__(message, EXIT_INPUT, hint, details)


class ImageError(TrajError):
    def __init__(self, message, hint=None, details=None):
        super().__init__(message, EXIT_IMAGE, hint, details)


class ConfigError(TrajError):
    def __init__(self, message, hint=None, details=None):
        super().__init__(message, EXIT_CONFIG, hint, details)


class OutputError(TrajError):
    def __init__(self, message, hint=None, details=None):
        super().__init__(message, EXIT_OUTPUT, hint, details)
