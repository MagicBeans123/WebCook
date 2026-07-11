"""冷启动 CLI 入口。"""

import logging
import sys

from config import config_log

from agent.runner import run

logger = logging.getLogger(__name__)


def main() -> None:
    config_log()
    try:
        exit_code = run()
    except KeyboardInterrupt:
        logger.info("用户中断")
        exit_code = 130
    except EOFError:
        logger.info("输入结束")
        exit_code = 130
    sys.exit(exit_code)


if __name__ == "__main__":
    main()
