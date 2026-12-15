from pathlib import Path

from mkdocs.structure.files import File


PROJECT_ROOT = Path(__file__).resolve().parent.parent


def on_files(files, config, **kwargs):
    # Share the official account QR code with both READMEs.
    files.append(File(
        "images/QRCode.png",
        src_dir=str(PROJECT_ROOT / "assets"),
        dest_dir=config.site_dir,
        use_directory_urls=config.use_directory_urls,
    ))


def on_page_markdown(markdown, **kwargs):
    version_file = PROJECT_ROOT / "VERSION"
    version = version_file.read_text(encoding="utf-8").strip()
    return markdown.replace("{{ blink_call_version }}", version)
