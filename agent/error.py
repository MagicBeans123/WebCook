class GraphError(Exception):
    """graph 流转中的基础错误"""
    def __init__(self, message: str = ""):
        super().__init__(message)
        self.message = message


class InvalidInputError(GraphError):
    """用户输入无效（非数字、负数等）"""
    def __init__(self, message: str = "输入无效，请输入正整数"):
        super().__init__(message)


class AccountGenerateError(GraphError):
    """账号生成写入数据库失败"""
    def __init__(self, message: str = "账号生成失败"):
        super().__init__(message)


class DataLoadError(GraphError):
    """从数据库加载待处理账号失败"""
    def __init__(self, message: str = "没有待处理的账号，请先生成"):
        super().__init__(message)


class ProcessError(GraphError):
    """处理账号（发帖）失败"""
    def __init__(self, message: str = "处理失败，跳过当前账号"):
        super().__init__(message)


class FormatDocError(GraphError):
    """加载或解析 API 文档失败"""
    def __init__(self, message: str = "API 文档处理失败"):
        super().__init__(message)


class MatchApiError(GraphError):
    """接口识别与关键词索引失败"""
    def __init__(self, message: str = "接口识别失败"):
        super().__init__(message)


class RegisterError(GraphError):
    """账号注册失败"""
    def __init__(self, message: str = "注册失败"):
        super().__init__(message)


class LoginError(GraphError):
    """账号登录失败"""
    def __init__(self, message: str = "登录失败"):
        super().__init__(message)
