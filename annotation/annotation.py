import functools
import logging

logger = logging.getLogger(__name__)


def print_before_execution():
    def decorator(func):
        @functools.wraps(func)
        def wrapper(*args, **kwargs):
            logger.info("正在执行节点：%s", func.__name__)
            return func(*args, **kwargs)
        return wrapper
    return decorator


def set_state():
    def decorator(func):
        @functools.wraps(func)
        def wrapper(*args, **kwargs):
            state = kwargs.get("state")
            if state is None and args:
                state = args[0]
            if state is not None:
                state.state = func.__name__
            return func(*args, **kwargs)
        return wrapper
    return decorator
