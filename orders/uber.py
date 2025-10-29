"""Playwright-based automation that logs into Uber Eats and places orders."""
from __future__ import annotations

import contextlib
import re
from pathlib import Path
from typing import Optional

import pyotp
from playwright.async_api import (  # type: ignore[import-not-found]
    Browser,
    BrowserContext,
    Page,
    TimeoutError as PlaywrightTimeoutError,
    async_playwright,
)

from .models import FavoriteOrder


_COPY_BUTTON_TEXTS = [
    "Copy order",
    "Copy and checkout",
    "Copy items",
]
_CHECKOUT_BUTTON_TEXTS = [
    "Go to checkout",
    "Review order",
    "Go to cart",
    "Checkout",
]
_PROMO_BUTTON_TEXTS = [
    "Apply promo",
    "Apply promotion",
    "Apply offer",
]
_PLACE_ORDER_BUTTON_TEXTS = [
    "Place order",
    "Place order and pay",
    "Place order now",
]


class UberEatsClient:
    """Drive the Uber Eats web experience through Playwright."""

    def __init__(
        self,
        *,
        email: str,
        password: str,
        state_path: str,
        totp_secret: Optional[str] = None,
        auto_apply_promos: bool = True,
        payment_label: Optional[str] = None,
        default_delivery_address: Optional[str] = None,
    ) -> None:
        self.email = email
        self.password = password
        self.totp_secret = totp_secret
        self.auto_apply_promos = auto_apply_promos
        self.payment_label = payment_label
        self.default_delivery_address = default_delivery_address

        self._state_path = Path(state_path)
        self._state_path.parent.mkdir(parents=True, exist_ok=True)

    async def trigger_order(self, favorite: FavoriteOrder) -> str:
        """Copy the provided group order (if any) and submit checkout."""
        async with async_playwright() as playwright:
            browser = await playwright.chromium.launch(headless=True)
            context = await self._create_context(browser)
            page = await context.new_page()

            try:
                await self._ensure_logged_in(page)
                await self._prepare_cart(page, favorite)
                confirmation = await self._checkout(page, favorite)
                await context.storage_state(path=str(self._state_path))
                return confirmation
            finally:
                await page.close()
                await context.close()
                await browser.close()

    async def _create_context(self, browser: Browser) -> BrowserContext:
        storage_state = str(self._state_path) if self._state_path.exists() else None
        return await browser.new_context(storage_state=storage_state)

    # ------------------------------------------------------------------
    async def _ensure_logged_in(self, page: Page) -> None:
        await page.goto("https://www.ubereats.com/", wait_until="domcontentloaded")
        await self._dismiss_overlays(page)

        if await self._is_signed_in(page):
            return

        await self._click_matching_button(page, ["Sign in", "Log in"])
        await page.wait_for_load_state("networkidle")
        await self._dismiss_overlays(page)

        email_input = page.locator('input[type="email"], input[name="email"]')
        await email_input.first.wait_for(timeout=15000)
        await email_input.first.fill(self.email)
        await self._click_matching_button(page, ["Next", "Continue", "Done"])

        password_input = page.locator('input[type="password"], input[name="password"]')
        await password_input.first.wait_for(timeout=15000)
        await password_input.first.fill(self.password)
        await self._click_matching_button(page, ["Next", "Continue", "Done", "Sign in"])

        if self.totp_secret:
            await self._submit_totp_if_needed(page)

        await self._wait_until_signed_in(page)

    async def _is_signed_in(self, page: Page) -> bool:
        account_button = page.locator('[data-testid="account"]')
        if await account_button.count():
            return True
        profile_avatar = page.locator('[data-testid="user-avatar"], [data-testid="profile-menu-trigger"]')
        return await profile_avatar.count() > 0

    async def _wait_until_signed_in(self, page: Page) -> None:
        try:
            await page.wait_for_selector(
                '[data-testid="user-avatar"], [data-testid="profile-menu-trigger"], [data-testid="account"]',
                timeout=30000,
            )
        except PlaywrightTimeoutError as exc:  # noqa: BLE001
            raise RuntimeError("Timed out waiting for Uber Eats login to complete") from exc

    async def _submit_totp_if_needed(self, page: Page) -> None:
        totp_inputs = page.locator(
            'input[autocomplete="one-time-code"], input[name*="otp" i], input[type="tel"]'
        )
        try:
            await totp_inputs.first.wait_for(timeout=5000)
        except PlaywrightTimeoutError:
            return

        code = pyotp.TOTP(self.totp_secret).now()
        if await totp_inputs.count() > 1:
            digits = list(code)
            for index in range(await totp_inputs.count()):
                if not digits:
                    break
                await totp_inputs.nth(index).fill(digits.pop(0))
        else:
            await totp_inputs.first.fill(code)

        await self._click_matching_button(page, ["Verify", "Submit", "Continue", "Done"])

    # ------------------------------------------------------------------
    async def _prepare_cart(self, page: Page, favorite: FavoriteOrder) -> None:
        if favorite.group_order_url:
            await self._copy_group_order(page, favorite)
        elif favorite.items:
            await self._rebuild_from_items(page, favorite)
        else:
            raise RuntimeError(
                "Favorite does not include a group order link or item list to rebuild the cart."
            )

    async def _copy_group_order(self, page: Page, favorite: FavoriteOrder) -> None:
        await page.goto(favorite.group_order_url, wait_until="domcontentloaded")
        await page.wait_for_load_state("networkidle")
        await self._dismiss_overlays(page)

        try:
            await self._click_matching_button(page, _COPY_BUTTON_TEXTS)
        except RuntimeError as exc:
            raise RuntimeError(
                "Unable to find the 'Copy order' button on the group order page."
            ) from exc

        # Some flows display a confirm modal after copying
        with contextlib.suppress(RuntimeError):
            await self._click_matching_button(page, _CHECKOUT_BUTTON_TEXTS, timeout=5000)

        await page.wait_for_load_state("networkidle")
        await self._dismiss_overlays(page)

    async def _rebuild_from_items(self, page: Page, favorite: FavoriteOrder) -> None:
        # Fallback routine if the group order cannot be copied. This does not handle modifiers
        # perfectly but keeps a basic flow working.
        await page.goto("https://www.ubereats.com/", wait_until="domcontentloaded")
        await self._dismiss_overlays(page)

        search_input = page.get_by_placeholder(re.compile("What are you craving|Search Uber Eats", re.I))
        if not await search_input.count():
            raise RuntimeError(
                "Could not locate the Uber Eats search box to rebuild the order manually."
            )
        await search_input.first.click()
        await search_input.first.fill(favorite.restaurant)
        await search_input.first.press("Enter")
        await page.wait_for_load_state("networkidle")

        restaurant_link = page.get_by_role("link", name=re.compile(re.escape(favorite.restaurant), re.I))
        if not await restaurant_link.count():
            raise RuntimeError(f"Could not find restaurant named {favorite.restaurant!r}.")
        await restaurant_link.first.click()
        await page.wait_for_load_state("networkidle")

        for item in favorite.items:
            item_locator = page.get_by_role("button", name=re.compile(re.escape(item), re.I))
            if not await item_locator.count():
                raise RuntimeError(f"Unable to locate menu item {item!r} while rebuilding cart.")
            await item_locator.first.click()
            await page.wait_for_load_state("networkidle")
            add_to_cart_button = page.get_by_role("button", name=re.compile("Add to order|Add to cart", re.I))
            await add_to_cart_button.first.wait_for(timeout=10000)
            await add_to_cart_button.first.click()
            await page.wait_for_timeout(1000)

        await page.goto("https://www.ubereats.com/cart", wait_until="networkidle")
        await self._dismiss_overlays(page)

    # ------------------------------------------------------------------
    async def _checkout(self, page: Page, favorite: FavoriteOrder) -> str:
        await self._ensure_delivery_address(page, favorite)
        await self._ensure_payment_method(page)

        if self.auto_apply_promos:
            await self._apply_promos(page)

        await self._click_matching_button(page, _PLACE_ORDER_BUTTON_TEXTS)
        await page.wait_for_load_state("networkidle")

        tracking_link = await self._extract_tracking_link(page)
        if tracking_link:
            return f"Tracking link: {tracking_link}"
        return "Order submitted successfully."

    async def _ensure_delivery_address(self, page: Page, favorite: FavoriteOrder) -> None:
        address = favorite.delivery_address or self.default_delivery_address
        if not address:
            return

        await self._dismiss_overlays(page)

        address_button = page.get_by_role("button", name=re.compile("Delivery address|Change", re.I))
        if await address_button.count():
            try:
                await address_button.first.click()
                await page.wait_for_load_state("networkidle")
            except PlaywrightTimeoutError:
                return

            address_option = page.get_by_role("button", name=re.compile(re.escape(address), re.I))
            if await address_option.count():
                await address_option.first.click()
                with contextlib.suppress(RuntimeError):
                    await self._click_matching_button(page, ["Save", "Done", "Confirm"], timeout=5000)

    async def _ensure_payment_method(self, page: Page) -> None:
        if not self.payment_label:
            return

        change_payment_button = page.get_by_role("button", name=re.compile("Payment", re.I))
        if not await change_payment_button.count():
            return

        await change_payment_button.first.click()
        await page.wait_for_load_state("networkidle")

        payment_option = page.get_by_role("button", name=re.compile(re.escape(self.payment_label), re.I))
        if await payment_option.count():
            await payment_option.first.click()
            with contextlib.suppress(RuntimeError):
                await self._click_matching_button(page, ["Save", "Done", "Confirm"], timeout=5000)

    async def _apply_promos(self, page: Page) -> None:
        for label in _PROMO_BUTTON_TEXTS:
            with contextlib.suppress(RuntimeError):
                await self._click_matching_button(page, [label], timeout=1000)
                await page.wait_for_timeout(500)

    async def _extract_tracking_link(self, page: Page) -> Optional[str]:
        try:
            await page.wait_for_timeout(3000)
            link = await page.wait_for_selector('a[href*="ubereats.com/track"], a[href*="/orders/"]', timeout=10000)
        except PlaywrightTimeoutError:
            return None
        return await link.get_attribute("href")

    # ------------------------------------------------------------------
    async def _dismiss_overlays(self, page: Page) -> None:
        # Accept cookies, close banners, etc.
        for text in ["Accept", "Close", "Got it", "Dismiss"]:
            with contextlib.suppress(RuntimeError):
                await self._click_matching_button(page, [text], timeout=1000)

    async def _click_matching_button(
        self, page: Page, labels: list[str], timeout: int = 15000
    ) -> None:
        for label in labels:
            locator = page.get_by_role("button", name=re.compile(label, re.I))
            if await locator.count():
                try:
                    await locator.first.click(timeout=timeout)
                except PlaywrightTimeoutError as exc:  # noqa: BLE001
                    raise RuntimeError(f"Timed out clicking button labelled {label!r}") from exc
                await page.wait_for_timeout(300)
                return
        raise RuntimeError(f"Could not find any button matching: {', '.join(labels)}")

