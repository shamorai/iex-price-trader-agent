import reflex as rx

config = rx.Config(
    app_name="iex_console",
    api_url="https://iex-price-trader-agent-1.onrender.com",
    # cors_allowed_origins=[
    #     "https://iex-trader-terminal.vercel.app",
    #     "http://localhost:3000",
    # ],
    cors_allowed_origins=["*"],
    
    plugins=[
        rx.plugins.RadixThemesPlugin(
            theme=rx.theme(appearance="dark", accent_color="cyan")
        )
    ],
    disable_plugins=[rx.plugins.sitemap.SitemapPlugin],
)