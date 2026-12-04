import importlib.util
import logging
import os
from importlib import resources
from pathlib import Path

import typer
from babel.messages.frontend import CommandLineInterface
from babel.messages.pofile import read_po

from brickworks.config import BrickConfig, get_bricks
from brickworks.mason.cli import app

i18n_app = typer.Typer(no_args_is_help=True)

tenant_app = typer.Typer()
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

DOMAIN = "emails"
LOCALES = ["sr"]  # don't need en because it is the source
EMAIL_TEMPLATES_SUBDIR = Path("templates") / "email"
LOCALE_SUBDIR = Path("locale")

# babel.cfg lives at the root of the brickworks package
_BABEL_CFG = str(resources.files("brickworks").parent / "babel.cfg")  # type: ignore


def _brick_package_dir(brick: BrickConfig) -> Path | None:
    """Resolve the on-disk directory for a brick's Python package."""
    spec = importlib.util.find_spec(brick.module_id)
    if spec is None:
        return None
    # Regular package: spec.origin is the __init__.py
    if spec.origin:
        return Path(spec.origin).parent
    # Namespace package: use the first search location
    if spec.submodule_search_locations:
        return Path(next(iter(spec.submodule_search_locations)))
    return None


def extract_translations_from_brick(brick: BrickConfig) -> bool:
    """
    Run pybabel extract for the brick's email templates.
    Returns True if the brick has email templates (and extraction was run).
    """
    pkg_dir = _brick_package_dir(brick)
    if pkg_dir is None:
        return False

    templates_dir = pkg_dir / EMAIL_TEMPLATES_SUBDIR
    if not templates_dir.is_dir():
        return False

    locale_dir = pkg_dir / LOCALE_SUBDIR
    locale_dir.mkdir(exist_ok=True)

    pot_file = locale_dir / f"{DOMAIN}.pot"

    CommandLineInterface().run(
        [
            "pybabel",
            "-q",
            "extract",
            "-F",
            _BABEL_CFG,
            "--omit-header",
            "--no-wrap",
            "--sort-output",
            "-o",
            str(pot_file),
            str(pkg_dir),
        ]
    )
    return True


def update_translations_for_brick(brick: BrickConfig) -> None:
    """
    Run pybabel update for every language already initialised in the brick's locale dir.
    """
    pkg_dir = _brick_package_dir(brick)
    if pkg_dir is None:
        return

    locale_dir = pkg_dir / LOCALE_SUBDIR
    pot_file = locale_dir / f"{DOMAIN}.pot"

    if not pot_file.exists():
        return
    for lang in LOCALES:
        CommandLineInterface().run(
            [
                "pybabel",
                "-q",
                "update",
                "--init-missing",
                "--ignore-obsolete",
                "--no-wrap",
                "--omit-header",
                "--no-fuzzy-matching",
                "-l",
                lang,
                "-i",
                str(pot_file),
                "-d",
                str(locale_dir),
                "-D",
                DOMAIN,
            ]
        )


def get_translation_issues_for_brick(brick: BrickConfig) -> list[tuple[str, str]]:
    """Print a summary of untranslated strings for all locales."""
    pkg_dir = _brick_package_dir(brick)
    if pkg_dir is None:
        raise ValueError(f"Could not find package for brick {brick.module_id}")

    locale_dir = pkg_dir / LOCALE_SUBDIR
    issues: list[tuple[str, str]] = []

    for lang in LOCALES:
        po_file = locale_dir / lang / "LC_MESSAGES" / f"{DOMAIN}.po"
        if not po_file.exists():
            continue

        with po_file.open("rb") as f:
            catalog = read_po(f, locale=lang)
        untranslated = [m for m in catalog if m.id and not m.string]
        for m in untranslated:
            issues.append((str(po_file.relative_to(os.getcwd())), str(m.id)))
    return issues


def compile_brick(brick: BrickConfig) -> None:  # noqa: A001
    pkg_dir = _brick_package_dir(brick)
    if pkg_dir is None:
        raise ValueError(f"Could not find package for brick {brick.module_id}")

    locale_dir = pkg_dir / LOCALE_SUBDIR
    if not locale_dir.is_dir():
        raise ValueError(f"Locale directory {locale_dir} does not exist for brick {brick.module_id}")

    CommandLineInterface().run(
        [
            "pybabel",
            "-q",
            "compile",
            "-f",
            "-d",
            str(locale_dir),
            "-D",
            DOMAIN,
        ]
    )


@i18n_app.command(name="compile")
def compile_all_bricks() -> None:
    bricks = get_bricks()
    for brick in bricks:
        had_templates = extract_translations_from_brick(brick)
        if had_templates:
            compile_brick(brick)


@i18n_app.command(name="update")
def update_translations() -> None:
    bricks = get_bricks()
    issues: list[tuple[str, str]] = []
    for brick in bricks:
        had_templates = extract_translations_from_brick(brick)
        if had_templates:
            update_translations_for_brick(brick)
            brick_issues = get_translation_issues_for_brick(brick)
            issues.extend(brick_issues)

    for po_file, msg in issues:
        logger.warning(f"[{po_file}] untranslated message: '{msg}'")

    if not issues:
        logger.info("Translations are up to date.")
    else:
        logger.warning("There are untranslated messages. Please translate them and run 'i18n compile'.")


app.add_typer(i18n_app, name="i18n", help="Manage email template translations")


if __name__ == "__main__":
    update_translations()
