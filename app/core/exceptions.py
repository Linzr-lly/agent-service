class ApplicationError(Exception):
    """应用业务异常基类"""

    status_code: int = 500                # 默认状态码
    code: str = "APPLICATION_ERROR"       # 默认异常code
    message: str = "服务器内部错误"        # 默认异常提示\


class AuthenticationError(ApplicationError):
    """认证失败：令牌缺失、无效或过期。"""

    status_code = 401
    code = "AUTHENTICATION_FAILED"
    message = "认证失败"


class UserAlreadyExistsError(ApplicationError):
    """注册时用户名已存在。"""

    status_code = 409
    code = "USER_ALREADY_EXISTS"
    message = "用户名已存在"


