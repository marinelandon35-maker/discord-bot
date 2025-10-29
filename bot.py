"""Discord bot entry point for Uber Eats automation."""
from __future__ import annotations

from datetime import datetime
from typing import Optional

import discord
from discord import app_commands
from discord.ext import commands

from config import load_settings
from orders.models import FavoriteOrder
from orders.scheduler import OrderScheduler
from orders.storage import OrderStorage
from orders.uber import UberEatsClient

DATE_INPUT_FORMAT = "%Y-%m-%d %H:%M"


def parse_schedule_time(raw: str) -> datetime:
    """Parse a schedule timestamp string in the user's local timezone."""
    naive = datetime.strptime(raw, DATE_INPUT_FORMAT)
    local_tz = datetime.now().astimezone().tzinfo
    return naive.replace(tzinfo=local_tz)


class UberEatsBot(commands.Bot):
    def __init__(self) -> None:
        intents = discord.Intents.default()
        super().__init__(command_prefix="!", intents=intents)
        self.settings = load_settings()
        self.storage = OrderStorage()
        self.uber_client = UberEatsClient(
            email=self.settings.uber_email,
            password=self.settings.uber_password,
            state_path=self.settings.uber_state_path,
            totp_secret=self.settings.uber_totp_secret,
            auto_apply_promos=self.settings.uber_auto_apply_promos,
            payment_label=self.settings.uber_payment_label,
            default_delivery_address=self.settings.default_delivery_address,
        )
        self.scheduler = OrderScheduler(self.storage, submit_callback=self._submit_order)

    async def setup_hook(self) -> None:
        await self.tree.sync()
        self.scheduler.start()

    async def close(self) -> None:
        self.scheduler.shutdown()
        await super().close()

    # --------------------------------------------------------------
    async def _submit_order(self, favorite: FavoriteOrder, scheduled) -> None:
        try:
            confirmation = await self.uber_client.trigger_order(favorite)
        except Exception as exc:  # noqa: BLE001
            channel = self.get_channel(scheduled.channel_id)
            if isinstance(channel, (discord.TextChannel, discord.Thread)):
                await channel.send(f"Failed to submit scheduled order: {exc}")
            return

        channel = self.get_channel(scheduled.channel_id)
        if isinstance(channel, (discord.TextChannel, discord.Thread)):
            await channel.send(
                f"✅ Scheduled order for **{favorite.name}** placed successfully! {confirmation}"
            )


bot = UberEatsBot()


# ---------------------------------------------------------------------------
# Slash commands
# ---------------------------------------------------------------------------


def _favorite_to_embed(favorite: FavoriteOrder) -> discord.Embed:
    embed = discord.Embed(title=favorite.name, description=favorite.restaurant)
    embed.add_field(name="Items", value="\n".join(favorite.items) or "(none)", inline=False)
    if favorite.notes:
        embed.add_field(name="Notes", value=favorite.notes, inline=False)
    if favorite.group_order_url:
        embed.add_field(name="Group order", value=favorite.group_order_url, inline=False)
    if favorite.delivery_address:
        embed.add_field(name="Delivery", value=favorite.delivery_address, inline=False)
    return embed


@bot.tree.command(name="add_favorite", description="Save a go-to Uber Eats order")
@app_commands.describe(
    name="Friendly name for the order",
    restaurant="Restaurant name",
    items="Comma-separated list of items",
    notes="Optional delivery or customization notes",
    group_order_url="Optional share link for cloning a group order",
)
async def add_favorite(
    interaction: discord.Interaction,
    name: str,
    restaurant: str,
    items: str,
    notes: Optional[str] = None,
    group_order_url: Optional[str] = None,
) -> None:
    await interaction.response.defer(thinking=True)
    if bot.storage.find_favorite_by_name(name):
        await interaction.followup.send("A favorite with that name already exists.", ephemeral=True)
        return

    parsed_items = [item.strip() for item in items.split(",") if item.strip()]
    delivery = bot.settings.default_delivery_address
    favorite = FavoriteOrder.create(
        name=name,
        restaurant=restaurant,
        items=parsed_items,
        notes=notes,
        group_order_url=group_order_url,
        delivery_address=delivery,
    )
    bot.storage.upsert_favorite(favorite)

    embed = _favorite_to_embed(favorite)
    await interaction.followup.send(
        content="Favorite saved!",
        embed=embed,
        ephemeral=True,
    )


@bot.tree.command(name="list_favorites", description="Show saved Uber Eats orders")
async def list_favorites(interaction: discord.Interaction) -> None:
    favorites = bot.storage.list_favorites()
    if not favorites:
        await interaction.response.send_message(
            "You have no favorites yet. Use /add_favorite to store one!",
            ephemeral=True,
        )
        return

    embeds = [_favorite_to_embed(favorite) for favorite in favorites]
    await interaction.response.send_message(embeds=embeds, ephemeral=True)


@bot.tree.command(name="delete_favorite", description="Remove a saved favorite order")
@app_commands.describe(name="Name of the favorite to delete")
async def delete_favorite(interaction: discord.Interaction, name: str) -> None:
    favorite = bot.storage.find_favorite_by_name(name)
    if not favorite:
        await interaction.response.send_message("Favorite not found.", ephemeral=True)
        return

    bot.storage.delete_favorite(favorite.id)
    await interaction.response.send_message(
        f"Removed favorite **{favorite.name}**.", ephemeral=True
    )


@bot.tree.command(name="order_now", description="Immediately submit a saved order")
@app_commands.describe(name="Name of the favorite to order")
async def order_now(interaction: discord.Interaction, name: str) -> None:
    favorite = bot.storage.find_favorite_by_name(name)
    if not favorite:
        await interaction.response.send_message("Favorite not found.", ephemeral=True)
        return

    await interaction.response.defer(thinking=True)
    try:
        confirmation = await bot.uber_client.trigger_order(favorite)
    except Exception as exc:  # noqa: BLE001
        await interaction.followup.send(f"Failed to trigger automation: {exc}", ephemeral=True)
        return

    await interaction.followup.send(
        f"✅ Order for **{favorite.name}** submitted! {confirmation}",
        ephemeral=False,
    )


@bot.tree.command(name="schedule_order", description="Schedule a favorite for later")
@app_commands.describe(
    name="Name of the favorite to schedule",
    when=f"When to order (format: {DATE_INPUT_FORMAT})",
)
async def schedule_order(interaction: discord.Interaction, name: str, when: str) -> None:
    favorite = bot.storage.find_favorite_by_name(name)
    if not favorite:
        await interaction.response.send_message("Favorite not found.", ephemeral=True)
        return

    try:
        run_at = parse_schedule_time(when)
    except ValueError:
        await interaction.response.send_message(
            f"Invalid datetime. Please use {DATE_INPUT_FORMAT} (24h).",
            ephemeral=True,
        )
        return

    if run_at <= datetime.now(run_at.tzinfo):
        await interaction.response.send_message(
            "Scheduled time must be in the future.",
            ephemeral=True,
        )
        return

    scheduled = bot.scheduler.schedule(
        favorite,
        run_at,
        channel_id=interaction.channel_id,
        guild_id=interaction.guild_id or 0,
    )

    await interaction.response.send_message(
        f"Scheduled **{favorite.name}** for {run_at.isoformat()} (ID: {scheduled.id}).",
        ephemeral=False,
    )


@bot.tree.command(name="list_scheduled", description="Show upcoming scheduled orders")
async def list_scheduled(interaction: discord.Interaction) -> None:
    scheduled_orders = bot.storage.list_scheduled()
    if not scheduled_orders:
        await interaction.response.send_message("No upcoming orders.", ephemeral=True)
        return

    lines = []
    for scheduled in scheduled_orders:
        favorite = bot.storage.get_favorite(scheduled.favorite_id)
        if not favorite:
            continue
        lines.append(
            f"**{favorite.name}** at {scheduled.run_at.isoformat()} (ID: {scheduled.id})"
        )

    if not lines:
        await interaction.response.send_message("No upcoming orders.", ephemeral=True)
        return

    await interaction.response.send_message("\n".join(lines), ephemeral=True)


@bot.tree.command(name="cancel_scheduled", description="Cancel a scheduled order by ID")
@app_commands.describe(identifier="Scheduled order ID")
async def cancel_scheduled(interaction: discord.Interaction, identifier: str) -> None:
    success = bot.scheduler.cancel(identifier)
    if not success:
        await interaction.response.send_message("Could not find that scheduled order.", ephemeral=True)
        return
    await interaction.response.send_message(
        f"Scheduled order {identifier} cancelled.",
        ephemeral=True,
    )


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def main() -> None:
    bot.run(bot.settings.discord_token)


if __name__ == "__main__":
    main()
