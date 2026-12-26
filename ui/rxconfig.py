import reflex as rx

config = rx.Config(
    app_name="iex_console",
    plugins=[
        rx.plugins.RadixThemesPlugin(
            theme=rx.theme(appearance="dark", accent_color="cyan")
        )
    ],
)