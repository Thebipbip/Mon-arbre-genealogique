"""Lance l'application dans une fenêtre Windows native (WebView2 via pywebview)."""
import webview

from .api import Api
from .paths import ui_dir


def run():
    api = Api()
    window = webview.create_window(
        "Mon arbre généalogique", url=str(ui_dir() / "index.html"), js_api=api,
        width=1440, height=900, min_size=(1100, 700), background_color="#f4f1ea",
    )
    api._window = window  # attribut privé : non exposé à JavaScript
    webview.start(debug=False)


if __name__ == "__main__":
    run()
