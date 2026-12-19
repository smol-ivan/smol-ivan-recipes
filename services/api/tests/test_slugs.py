import pytest

from app.slugs import MAX_SLUG_LENGTH, is_valid_slug, slugify, with_suffix


@pytest.mark.parametrize(
    ("title", "slug"),
    [
        ("Salmón glaseado", "salmon-glaseado"),
        ("Crema de calabaza y piña", "crema-de-calabaza-y-pina"),
        ("  Año nuevo!!  ", "ano-nuevo"),
        ("Pollo 3 -- ajos", "pollo-3-ajos"),
        ("¿¡???!", "receta"),
        ("", "receta"),
    ],
)
def test_slugify(title: str, slug: str) -> None:
    assert slugify(title) == slug
    assert is_valid_slug(slug)


def test_slugify_respects_the_length_limit() -> None:
    slug = slugify("a" * 150 + " " + "b" * 150)
    assert len(slug) <= MAX_SLUG_LENGTH
    assert is_valid_slug(slug)


def test_with_suffix_keeps_the_slug_valid_and_short() -> None:
    assert with_suffix("salmon", 2) == "salmon-2"
    long = with_suffix(slugify("a" * 300), 12)
    assert long.endswith("-12")
    assert is_valid_slug(long)


def test_is_valid_slug_rejects_the_bad_ones() -> None:
    assert not any(is_valid_slug(s) for s in ("", "Salmón", "a--b", "-a", "a-", "a b"))
