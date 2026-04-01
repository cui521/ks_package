from .env import promoter_ids
from . import login_recovery_patch  # noqa: F401
from .users import User
from .promoter import PromoterX
from .export import export_xlsx_v2

def main():
    promoter_x = PromoterX(promoter_ids, [User("崔子灵食品店")])
    promoter_x.get(
        wait=4,
        keep_page_num=6,
        ignore_valid=True,
        batch_pause_every=3,
        batch_pause_seconds=5,
    )
    export_xlsx_v2()

if __name__ == "__main__":
    main()
