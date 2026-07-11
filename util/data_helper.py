from config.config import cursor, conn
from util._account_generate import generate_account
class DataHelper:

    @staticmethod
    def generate_account(num:int):
        generate_account(num)

    @staticmethod
    def _show_handled():
        row = cursor.execute(
            "SELECT cursor FROM global_progress WHERE id = 1"
        ).fetchone()
        return row[0] if row else 0

    @staticmethod
    def show_all():
        all_accounts = cursor.execute('SELECT COUNT(*) FROM accounts').fetchone()
        return all_accounts[0]

    @staticmethod
    def show_not_handled():
        handled = DataHelper._show_handled()
        return DataHelper.show_all()-handled

    @staticmethod
    def update_cursor():
        cursor.execute(
            "UPDATE global_progress SET cursor = cursor + 1 WHERE id = 1"
        )
        conn.commit()

    @staticmethod
    def load_left(num: int):
        handled = DataHelper._show_handled()
        rows = cursor.execute(
            'SELECT phone, password FROM accounts ORDER BY id LIMIT ? OFFSET ?',
            (num, handled)
        ).fetchall()
        return rows


if __name__ == '__main__':
    print(DataHelper.show_not_handled())
