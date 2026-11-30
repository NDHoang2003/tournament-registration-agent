from pathlib import Path
from typing import Any

from playwright.async_api import async_playwright


class BrowserSession:
    """Owns a persistent Chromium profile used for the authenticated session."""

    def __init__(self, user_data_dir: str, base_url: str, headless: bool = False) -> None:
        self.user_data_dir = str(Path(user_data_dir))
        self.base_url = base_url
        self.headless = headless
        self.pw: Any = None
        self.context: Any = None
        self.page: Any = None

    async def __aenter__(self) -> "BrowserSession":
        self.pw = await async_playwright().start()
        try:
            self.context = await self.pw.chromium.launch_persistent_context(
                user_data_dir=self.user_data_dir,
                headless=self.headless,
                viewport={"width": 1440, "height": 900},
                locale="vi-VN",
                timezone_id="Asia/Ho_Chi_Minh",
            )
            self.page = (
                self.context.pages[0]
                if self.context.pages
                else await self.context.new_page()
            )
            await self.page.goto(self.base_url, wait_until="domcontentloaded")
            return self
        except Exception:
            if self.context is not None:
                await self.context.close()
            await self.pw.stop()
            raise

    async def ensure_login(self) -> None:
        print("Đăng nhập thủ công trong cửa sổ Chromium nếu cần.")
        input("Sau khi đăng nhập xong, nhấn Enter để tiếp tục...")

    async def __aexit__(self, exc_type: Any, exc: Any, traceback: Any) -> None:
        if self.context is not None:
            await self.context.close()
        if self.pw is not None:
            await self.pw.stop()
