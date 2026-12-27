import reflex as rx

config = rx.Config(
    app_name="iex_console",
    api_url="https://iex-price-trader-agent.onrender.com",
    plugins=[
        rx.plugins.RadixThemesPlugin(
            theme=rx.theme(appearance="dark", accent_color="cyan")
        )
    ],
    disable_plugins=["reflex.plugins.sitemap.SitemapPlugin"],
)