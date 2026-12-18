"""Seed data: the six recipes of the original frontend mock and the ingredients they use.

Nutrient values are per 100 g. Ingredients with ``source=usda`` carry the FoodData Central
``fdcId`` of an SR Legacy food (data set 2018-04) and its values as published. A few SR Legacy
foods publish no total sugars; those are entered as 0 and marked below. Ingredients that USDA
does not cover, or covers only in another form (fresh instead of dried), are estimates with
``source=manual``; each one says where the estimate comes from.

Unit conversions come from the USDA portion weights of the same food where there is one
("1 clove = 3 g"), and are estimates otherwise. Densities are USDA's grams per tablespoon divided
by 14.787 ml.

Amounts in the recipes keep the unit they were written in; the seed converts them to grams with
:func:`app.units.to_grams`.
"""

from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import Decimal

from app.models.enums import IngredientSource, NoteType, RecipeCategory, RecipeRole
from app.nutrition import Nutrients

D = Decimal
USDA = IngredientSource.USDA
MANUAL = IngredientSource.MANUAL


@dataclass(frozen=True)
class IngredientSeed:
    name: str
    category: str
    per_100g: Nutrients
    source: IngredientSource
    source_id: str | None = None
    aliases: tuple[str, ...] = ()
    density_g_per_ml: Decimal | None = None
    conversions: dict[str, Decimal] = field(default_factory=dict)


def _n(
    kcal: str, protein: str, carbs: str, fat: str, fiber: str, sugar: str, sodium: str
) -> Nutrients:
    """Nutrients per 100 g, in the order kcal, protein, carbs, fat, fibre, sugars, sodium."""
    return Nutrients(
        kcal=D(kcal),
        protein_g=D(protein),
        carbs_g=D(carbs),
        fat_g=D(fat),
        fiber_g=D(fiber),
        sugar_g=D(sugar),
        sodium_mg=D(sodium),
    )


INGREDIENTS: tuple[IngredientSeed, ...] = (
    # Fish, salmon, Atlantic, farmed, raw. "filete" is the mock's own figure (2 fillets = 400 g).
    IngredientSeed(
        name="salmón",
        category="pescado",
        aliases=("salmón del Atlántico", "filete de salmón"),
        source=USDA,
        source_id="175167",
        conversions={"filete": D(200)},
        per_100g=_n("208", "20.42", "0", "13.42", "0", "0", "59"),
    ),
    # Oil, canola. 1 tbsp = 14 g.
    IngredientSeed(
        name="aceite de canola",
        category="aceite",
        aliases=("aceite vegetal", "aceite neutro"),
        source=USDA,
        source_id="172336",
        density_g_per_ml=D("0.947"),
        per_100g=_n("884", "0", "0", "100", "0", "0", "0"),
    ),
    # Salt, table.
    IngredientSeed(
        name="sal",
        category="condimento",
        aliases=("sal de mar", "sal marina", "sal kosher", "sal en escamas"),
        source=USDA,
        source_id="173468",
        per_100g=_n("0", "0", "0", "0", "0", "0", "38758"),
    ),
    # Soy sauce made from soy and wheat (shoyu). 1 tbsp = 16 g.
    IngredientSeed(
        name="salsa de soya",
        category="condimento",
        aliases=("shoyu", "salsa de soja"),
        source=USDA,
        source_id="174277",
        density_g_per_ml=D("1.082"),
        per_100g=_n("53", "8.14", "4.93", "0.57", "0.8", "0.4", "5493"),
    ),
    # Not in SR Legacy. Estimate from the Japanese food composition tables (MEXT, hon-mirin):
    # about 43 % sugars, 14 % alcohol (the alcohol's energy is included in kcal).
    IngredientSeed(
        name="mirin",
        category="condimento",
        aliases=("hon mirin", "vino de arroz dulce"),
        source=MANUAL,
        density_g_per_ml=D("1.15"),
        per_100g=_n("241", "0.3", "43.2", "0", "0", "43.2", "3"),
    ),
    # Ginger root, raw.
    IngredientSeed(
        name="jengibre",
        category="verdura",
        aliases=("raíz de jengibre", "jengibre fresco"),
        source=USDA,
        source_id="169231",
        per_100g=_n("80", "1.82", "17.77", "0.75", "2", "1.7", "13"),
    ),
    # Garlic, raw. 1 clove = 3 g (USDA); a whole head is an estimate of 12-13 cloves.
    IngredientSeed(
        name="ajo",
        category="verdura",
        aliases=("ajo morado", "ajo blanco"),
        source=USDA,
        source_id="169230",
        conversions={"diente": D(3), "cabeza": D(40)},
        per_100g=_n("149", "6.36", "33.06", "0.5", "2.1", "1", "17"),
    ),
    # Honey.
    IngredientSeed(
        name="miel",
        category="endulzante",
        aliases=("miel de abeja",),
        source=USDA,
        source_id="169640",
        per_100g=_n("304", "0.3", "82.4", "0", "0.2", "82.12", "4"),
    ),
    # Seeds, sesame seeds, whole, roasted and toasted. USDA publishes no total sugars: 0.
    IngredientSeed(
        name="ajonjolí tostado",
        category="semilla",
        aliases=("sésamo tostado", "semillas de sésamo", "semillas de ajonjolí"),
        source=USDA,
        source_id="170151",
        per_100g=_n("565", "16.96", "25.74", "48", "14", "0", "11"),
    ),
    # Onions, spring or scallions (includes tops and bulb), raw. 1 medium = 15 g.
    IngredientSeed(
        name="cebollín",
        category="verdura",
        aliases=("cebolla de cambray", "cebollita de cambray", "cebolla de verdeo", "scallion"),
        source=USDA,
        source_id="170005",
        conversions={"tallo": D(15)},
        per_100g=_n("32", "1.83", "7.34", "0.19", "2.6", "2.33", "16"),
    ),
    # Oil, sesame, salad or cooking. 1 tbsp = 13.6 g.
    IngredientSeed(
        name="aceite de ajonjolí",
        category="aceite",
        aliases=("aceite de sésamo", "aceite de ajonjolí tostado", "aceite de sésamo tostado"),
        source=USDA,
        source_id="171016",
        density_g_per_ml=D("0.920"),
        per_100g=_n("884", "0", "0", "100", "0", "0", "0"),
    ),
    # Not in SR Legacy (the closest, home-made fish stock, is several times richer). Estimate
    # from MEXT (katsuo-kombu dashi).
    IngredientSeed(
        name="caldo dashi",
        category="caldo",
        aliases=("dashi",),
        source=MANUAL,
        density_g_per_ml=D(1),
        per_100g=_n("2", "0.3", "0.3", "0", "0", "0", "34"),
    ),
    # Miso.
    IngredientSeed(
        name="miso",
        category="condimento",
        aliases=("pasta de miso", "miso rojo", "miso blanco", "akamiso"),
        source=USDA,
        source_id="172442",
        per_100g=_n("198", "12.79", "25.37", "6.01", "5.4", "6.2", "3728"),
    ),
    # SR Legacy only has raw (fresh) wakame. Estimate for dried wakame from MEXT.
    IngredientSeed(
        name="alga wakame seca",
        category="alga",
        aliases=("wakame",),
        source=MANUAL,
        per_100g=_n("164", "13.6", "41.3", "1.6", "32.7", "0", "6600"),
    ),
    # MORI-NU, Tofu, silken, soft.
    IngredientSeed(
        name="tofu sedoso",
        category="soya",
        aliases=("tofu silken", "tofu suave"),
        source=USDA,
        source_id="174292",
        per_100g=_n("55", "4.8", "2.9", "2.7", "0.1", "1.31", "5"),
    ),
    # Mushrooms, shiitake, dried. 1 mushroom = 3.6 g.
    IngredientSeed(
        name="hongo shiitake deshidratado",
        category="hongo",
        aliases=("shiitake seco", "shiitake"),
        source=USDA,
        source_id="168436",
        conversions={"pieza": D("3.6")},
        per_100g=_n("296", "9.58", "75.37", "0.99", "11.5", "2.21", "13"),
    ),
    # Water, bottled, generic.
    IngredientSeed(
        name="agua",
        category="bebida",
        aliases=("agua filtrada", "agua mineral", "agua potable"),
        source=USDA,
        source_id="174158",
        density_g_per_ml=D(1),
        per_100g=_n("0", "0", "0", "0", "0", "0", "2"),
    ),
    # SR Legacy only has raw kelp. Estimate for dried kombu (ma-kombu) from MEXT.
    IngredientSeed(
        name="alga kombu",
        category="alga",
        aliases=("kombu",),
        source=MANUAL,
        per_100g=_n("170", "5.8", "64.3", "1.3", "32.1", "0", "2600"),
    ),
    # Pasta, dry, enriched.
    IngredientSeed(
        name="pasta seca",
        category="cereal",
        aliases=("espagueti", "spaghetti", "spaghettoni", "pasta de trigo duro"),
        source=USDA,
        source_id="169736",
        per_100g=_n("371", "13.04", "74.67", "1.51", "3.2", "2.67", "6"),
    ),
    # Cheese, romano.
    IngredientSeed(
        name="queso pecorino romano",
        category="lácteo",
        aliases=("pecorino", "queso romano"),
        source=USDA,
        source_id="171249",
        per_100g=_n("387", "31.8", "3.63", "26.94", "0", "0.73", "1433"),
    ),
    # Spices, pepper, black.
    IngredientSeed(
        name="pimienta negra",
        category="especia",
        aliases=("pimienta", "pimienta en grano"),
        source=USDA,
        source_id="170931",
        per_100g=_n("251", "10.39", "63.95", "3.26", "25.3", "0.64", "20"),
    ),
    # Chicken, broilers or fryers, meat and skin, raw.
    IngredientSeed(
        name="pollo con piel",
        category="ave",
        aliases=("pollo", "piezas de pollo"),
        source=USDA,
        source_id="171447",
        per_100g=_n("215", "18.6", "0", "15.06", "0", "0", "70"),
    ),
    # Oil, olive, salad or cooking. 1 tbsp = 13.5 g.
    IngredientSeed(
        name="aceite de oliva",
        category="aceite",
        aliases=("aceite de oliva virgen extra",),
        source=USDA,
        source_id="171413",
        density_g_per_ml=D("0.913"),
        per_100g=_n("884", "0", "0", "100", "0", "0", "2"),
    ),
    # Lemons, raw, without peel. 1 fruit (2-1/8" dia) = 58 g.
    IngredientSeed(
        name="limón amarillo",
        category="fruta",
        aliases=("limón Meyer", "limón real", "lemon"),
        source=USDA,
        source_id="167746",
        conversions={"pieza": D(58)},
        per_100g=_n("29", "1.1", "9.32", "0.3", "2.8", "2.5", "2"),
    ),
    # Rosemary, fresh. USDA publishes no total sugars: 0. A sprig is an estimate (about 1 g).
    IngredientSeed(
        name="romero fresco",
        category="hierba",
        aliases=("romero",),
        source=USDA,
        source_id="173473",
        conversions={"rama": D(1)},
        per_100g=_n("131", "3.31", "20.7", "5.86", "14.1", "0", "26"),
    ),
    # Not in SR Legacy as dried calyces (only fresh roselle, 168170). Estimate: fresh roselle
    # scaled to dry matter (86.6 % water -> about 7.5x). Fibre and sugars are not published: 0.
    IngredientSeed(
        name="flor de jamaica",
        category="hierba",
        aliases=("jamaica", "hibisco", "flor de jamaica seca"),
        source=MANUAL,
        per_100g=_n("366", "7.2", "84.4", "4.8", "0", "0", "45"),
    ),
    # Spices, cardamom. USDA publishes no total sugars: 0. A pod is an estimate (about 0.2 g).
    IngredientSeed(
        name="cardamomo",
        category="especia",
        aliases=("cardamomo verde", "vainas de cardamomo"),
        source=USDA,
        source_id="170919",
        conversions={"vaina": D("0.2")},
        per_100g=_n("311", "10.76", "68.47", "6.7", "28", "0", "18"),
    ),
    # Ice is water; not a USDA food of its own. A cube is an estimate (about 25 g).
    IngredientSeed(
        name="hielo",
        category="bebida",
        aliases=("cubos de hielo",),
        source=MANUAL,
        conversions={"cubo": D(25)},
        per_100g=_n("0", "0", "0", "0", "0", "0", "0"),
    ),
    # Not in SR Legacy. Estimate: raw orange (169097) scaled to about 10 % residual moisture.
    # A slice is an estimate (about 3 g).
    IngredientSeed(
        name="naranja deshidratada",
        category="fruta",
        aliases=("rodajas de naranja deshidratada", "naranja seca"),
        source=MANUAL,
        conversions={"rodaja": D(3)},
        per_100g=_n("320", "6.4", "80", "0.8", "16", "64", "0"),
    ),
)


@dataclass(frozen=True)
class LineSeed:
    ingredient: str
    quantity: Decimal
    unit: str
    note: str | None = None
    optional: bool = False
    discarded: bool = False


@dataclass(frozen=True)
class GroupSeed:
    name: str
    lines: tuple[LineSeed, ...]


@dataclass(frozen=True)
class StepSeed:
    stage_label: str
    condition_label: str
    instruction: str


@dataclass(frozen=True)
class NoteSeed:
    type: NoteType
    related_to: str
    content: str
    created_at: datetime


@dataclass(frozen=True)
class RecipeSeed:
    slug: str
    title: str
    description: str
    category: RecipeCategory
    role: RecipeRole
    servings: int
    prep_min: int
    cook_min: int
    image_url: str
    tags: tuple[str, ...]
    groups: tuple[GroupSeed, ...]
    steps: tuple[StepSeed, ...]
    notes: tuple[NoteSeed, ...] = ()


def _line(
    ingredient: str,
    quantity: str | int,
    unit: str,
    note: str | None = None,
    *,
    discarded: bool = False,
) -> LineSeed:
    return LineSeed(
        ingredient=ingredient, quantity=D(quantity), unit=unit, note=note, discarded=discarded
    )


_IMAGE = "https://lh3.googleusercontent.com/aida-public/"
_ADDED_AT = datetime(2025, 1, 10, 12, 0, tzinfo=UTC)

RECIPES: tuple[RecipeSeed, ...] = (
    RecipeSeed(
        slug="salmon-glaseado-soya-jengibre",
        title="Salmón glaseado con soya, jengibre y sésamo tostado",
        description=(
            "Técnica de sellado en sartén de hierro colado con reducción agridulce de shoyu "
            "envejecido, mirin y raíz fresca de jengibre rallada finamente al microplane. Acabado "
            "con emulsión lacada de textura translúcida y semillas tostadas a 160°C."
        ),
        category=RecipeCategory.COMIDA,
        role=RecipeRole.PROTEIN,
        servings=2,
        prep_min=10,
        cook_min=15,
        image_url=_IMAGE
        + "AB6AXuCo4SN0aRb-Gu1gzSkGxqJFzi_tXN-nxoibw3CrkTaHxOaxWYl29WK0RPNcx1zxHMvRzo07LSJC7Cv8PDBJO-Mcn_AthbMpfgFIEi8lSUaydfPnBsYlKdJPOLtYrmTqtYPgAKbbDqi-d_gD1uNWiaTb2As9aXU1m91W1pte9JSqzUVyXNm7Fv0ae9fGkOHsAhWtfgpnVH_EwG5sINChm6vPhuzX0aB29QviDAMgChwiZNADDBq45knK",
        tags=("Pescado", "CenaRápida", "Proteico"),
        groups=(
            GroupSeed(
                "Base & Proteína",
                (
                    _line("salmón", 2, "filete", "fresco, con piel"),
                    _line("aceite de canola", 15, "ml", "o aceite neutro de cacahuate"),
                    _line("sal", 3, "g", "marina, en escamas finas"),
                ),
            ),
            GroupSeed(
                "Glaseado & Marinada",
                (
                    _line("salsa de soya", 45, "ml", "oscura fermentada (shoyu)"),
                    _line("mirin", 30, "ml", "auténtico japonés"),
                    _line("jengibre", 15, "g", "fresco, rallado fino"),
                    _line("ajo", 1, "diente", "morado, prensado o rallado"),
                    _line("miel", 20, "g", "pura de abeja, o azúcar mascabado"),
                ),
            ),
            GroupSeed(
                "Toppings & Emplatado",
                (
                    _line("ajonjolí tostado", 10, "g", "semillas de sésamo mixto"),
                    _line("cebollín", 2, "tallo", "en corte sesgado"),
                    _line("aceite de ajonjolí", 5, "ml", "puro, tostado"),
                ),
            ),
        ),
        steps=(
            StepSeed(
                "SECADO",
                "Temperatura ambiente · 10 min",
                "Retire los filetes de salmón del refrigerador 15 minutos antes de cocinar para "
                "atemperar las fibras musculares. Con papel absorbente de grado culinario, presione "
                "con firmeza la piel repetidas veces hasta remover toda la humedad superficial "
                "residual. Esta ausencia de líquido es el único factor determinante para conseguir "
                "una reacción de Maillard perfecta y una piel verdaderamente crujiente. Espolvoree "
                "una pizca ligera de sal marina sobre ambos lados.",
            ),
            StepSeed(
                "MEZCLA",
                "Tazón frío · 2 min",
                "En un cuenco pequeño de vidrio o cerámica, combine los 45 ml de salsa de soya, "
                "30 ml de mirin, la miel pura de abeja, el jengibre rallado fino (aprovechando sus "
                "jugos naturales) y el diente de ajo prensado. Bata enérgicamente con un tenedor o "
                "batidor de varillas pequeño hasta que la miel se disuelva por completo y la mezcla "
                "adquiera una consistencia homogénea y aromática. Reserve a un lado de la hornilla.",
            ),
            StepSeed(
                "SELLADO",
                "Fuego medio-alto · 4–5 min",
                "Caliente una sartén de fondo grueso (preferentemente hierro o acero inoxidable) a "
                "fuego medio-alto. Agregue los 15 ml de aceite vegetal hasta que relumbre pero sin "
                "humear excesivamente. Coloque los filetes con la piel hacia abajo, ejerciendo una "
                "presión suave y uniforme con una espátula de pescado durante los primeros 30 "
                "segundos para evitar que el pescado se encorve. Cocine sin mover hasta que la piel "
                "esté dorada, rígida y crujiente, y el color opaco suba tres cuartas partes del "
                "lomo.",
            ),
            StepSeed(
                "GLASEADO",
                "Fuego medio-bajo · 2–3 min",
                "Voltee cuidadosamente el salmón sobre el lomo de carne. Reduzca el fuego a nivel "
                "medio-bajo inmediatamente. Vierta la mezcla de glaseado de soya y jengibre "
                "alrededor de los filetes (no directamente sobre la piel crujiente). La salsa "
                "hervirá rápidamente en burbujas densas y brillantes; con una cuchara de mango "
                "largo, bañe continuamente la carne con la salsa reducida durante 90 segundos hasta "
                "que nape la superficie con un barniz caoba denso y translúcido.",
            ),
            StepSeed(
                "REPOSO",
                "Inmediato",
                "Traslade los filetes a platos tibios con la piel hacia arriba o lomo inclinado. "
                "Rocíe las últimas gotas del glaseado espeso sobre la carne, añada un hilo tenue de "
                "aceite puro de sésamo tostado y culmine con la lluvia de semillas de sésamo "
                "tostado y el scallion verde cortado al sesgo. Deje reposar 60 segundos antes del "
                "primer corte para que los jugos terminen de redistribuirse.",
            ),
        ),
        notes=(
            NoteSeed(
                NoteType.TECHNIQUE,
                "Piel de pescado",
                "Si la sartén no alcanza los 190°C antes de depositar el pescado, la piel absorberá "
                "la grasa en lugar de freírse por deshidratación instantánea. Nunca intente "
                'despegar el filete durante los primeros dos minutos: el pescado se "autolibera" '
                "de la superficie metálica exactamente en el momento en que las proteínas de la "
                "piel se caramelizan y sellan.",
                _ADDED_AT,
            ),
            NoteSeed(
                NoteType.SUBSTITUTION,
                "Mirin",
                "En caso de no disponer de Mirin tradicional, puede sustituirse por 25 ml de sake "
                "de cocina + 5 g de jarabe de agave o miel de maple grado A. Evite sustituir por "
                "vinagre de arroz sin añadir un edulcorante, ya que la acidez excesiva cuajaría "
                "prematuramente las albúminas superficiales del salmón.",
                _ADDED_AT,
            ),
        ),
    ),
    RecipeSeed(
        slug="sopa-de-miso-tofu-sedoso",
        title="Sopa de miso con tofu sedoso",
        description=(
            "Caldo dashi tradicional infusionado a fuego lento con pasta de miso rojo y blanco, "
            "cubos suaves de tofu sedoso, alga wakame hidratada y cebollín fresco."
        ),
        category=RecipeCategory.CREMA_SOPA,
        role=RecipeRole.COMPLETE,
        servings=2,
        prep_min=5,
        cook_min=15,
        image_url=_IMAGE
        + "AB6AXuDsx0TuoJa3uN4A_znKIKAf-DMix9H_gLbYw9amC2FZgV1PGib-H9uBBWJj1y-Hyo5isIM_R6qqM-cBaeqBB_d2Io_HxoyPnF85dOv8YvUJ3jFwg9YDhEhiVZkteSl1kEmdV4_CVUGprCHpHLEpjfoAejGZ9sHz1QiDnBwJhIqKdcQ-b5ntffwYy7iAvJIWNpPEK_zzuW8zyN3nDclMbJ8pBh3DjmebrP39yGA2jOTmzNmtmrSqw9l1",
        tags=("Sopas", "Japonesa", "Reconfortante"),
        groups=(
            GroupSeed(
                "Caldo & Base",
                (
                    _line("caldo dashi", 600, "ml", "kombu y katsuobushi"),
                    _line("miso", 40, "g", "rojo (awase o akamiso)"),
                    _line("alga wakame seca", 5, "g"),
                ),
            ),
            GroupSeed(
                "Guarnición & Toppings",
                (
                    _line("tofu sedoso", 200, "g", "en cubos de 1.5 cm"),
                    _line("cebollín", 2, "tallo", "rebanado fino"),
                ),
            ),
        ),
        steps=(
            StepSeed(
                "INFUSIÓN",
                "Fuego medio · 5 min",
                "Lleve el caldo dashi a ebullición suave en una cacerola pequeña. Añada el alga "
                "wakame y retire del fuego directo para no sobrecalentar el dashi.",
            ),
            StepSeed(
                "DISOLUCIÓN",
                "Sin hervir · 3 min",
                "Coloque la pasta miso en un colador pequeño sumergido parcialmente en el caldo. "
                "Con una cuchara, disuelva suavemente el miso para evitar grumos.",
            ),
            StepSeed(
                "FINALIZACIÓN",
                "Fuego mínimo · 2 min",
                "Agregue con cuidado los dados de tofu sedoso para que no se desmoronen. Caliente "
                "un minuto sin que vuelva a hervir a borbotones y sirva con cebollín.",
            ),
        ),
    ),
    RecipeSeed(
        slug="caldo-claro-shiitake-cebollin",
        title="Caldo claro de shiitake y cebollín",
        description=(
            "Consomé cristalino de hongos shiitake deshidratados a baja temperatura con ribbons "
            "de puerro tierno, jengibre laminado y semillas de sésamo blanco."
        ),
        category=RecipeCategory.CREMA_SOPA,
        role=RecipeRole.BASE,
        servings=4,
        prep_min=10,
        cook_min=25,
        image_url=_IMAGE
        + "AB6AXuDQULye5Cdb2P0cSNZysmyX3dg-RRSo3-QX8zBqJHXXFylj6x_Q9DPgUBrJ8xStWjkpy5kByVf2b8C1eS7ExC0ing35qr-MVRWtsCplEQLrbvn6Kxu_hnaj-yH5BRoj6uS_-iG_m6HEt-Qvw3MtI-MlykylVfD5ZIWx2xggu98aso4E_U1Plts2cA1uqqig-zHnFsMzRrLRill1JONUMMAFC6dA5CKFXTmyhch3eVVtXyfHcpZu5z5C",
        tags=("Sopas", "Vegano", "Umami"),
        groups=(
            GroupSeed(
                "Extracción de Hongos",
                (
                    _line("hongo shiitake deshidratado", 8, "pieza"),
                    _line("agua", 1000, "ml", "filtrada, fría"),
                    # Strained out with the muslin (step 2): adds no nutrition.
                    _line("alga kombu", 10, "g", "en tira", discarded=True),
                ),
            ),
            GroupSeed(
                "Sazón & Acabado",
                (
                    _line("salsa de soya", 20, "ml", "shoyu claro"),
                    _line("aceite de ajonjolí", 5, "ml"),
                    _line("cebollín", 3, "tallo", "en juliana fina"),
                ),
            ),
        ),
        steps=(
            StepSeed(
                "HIDRATACIÓN",
                "Fuego bajo · 15 min",
                "Hidrate los hongos shiitake y el kombu en agua filtrada a fuego muy lento sin "
                "sobrepasar 80°C para extraer la máxima concentración de ácido glutámico.",
            ),
            StepSeed(
                "FILTRADO",
                "Tamiz fino · 5 min",
                "Filtre el caldo a través de una muselina fina. Corte los shiitake en tiras "
                "delgadas e incorpórelos nuevamente al caldo con el toque de shoyu claro.",
            ),
        ),
    ),
    RecipeSeed(
        slug="pasta-cacio-e-pepe-artesanal",
        title="Pasta cacio e pepe artesanal",
        description=(
            "Emulsión clásica romana de queso Pecorino Romano añejado DOP con pimienta negra "
            "tostada Tellicherry majada al mortero y agua almidonada de cocción."
        ),
        category=RecipeCategory.COMIDA,
        role=RecipeRole.COMPLETE,
        servings=2,
        prep_min=5,
        cook_min=10,
        image_url=_IMAGE
        + "AB6AXuBcAWJvDgYUxoj_rczMnd4Iv8d5_OVe9mAsL-jw79qKW46ljH76rrCw74u_USMpSLQk4vUBCdEG0t5_zWIRT6wBUPSxNFxGaKQuK7MQwoizMgJhYK1HQoTwajX1817bVnn9LnhPFogvERNXVHsYVVnpZClFGUz-15Kh8envpSFOYWAfchUaJx-K82McSzw3JWkAEV3iRUIoYPenAMLHDTHFobL8labOt3t-N4un1GHxpyF2QTNt0P3P",
        tags=("Pasta", "ClásicoItaliano", "MínimoIngrediente"),
        groups=(
            GroupSeed(
                "Pasta & Cocción",
                (
                    _line("pasta seca", 200, "g", "spaghettoni de trigo duro"),
                    # Cooking water, drained: adds no nutrition.
                    _line("agua", 2000, "ml", "para hervir, con sal moderada", discarded=True),
                ),
            ),
            GroupSeed(
                "Emulsión de Queso y Pimienta",
                (
                    _line("queso pecorino romano", 120, "g", "DOP, rallado fino"),
                    _line("pimienta negra", 6, "g", "en grano, Tellicherry"),
                ),
            ),
        ),
        steps=(
            StepSeed(
                "TOSTADO",
                "Sartén seca · 3 min",
                "Tueste los granos de pimienta negra recién machacados en una sartén amplia a "
                "fuego medio hasta liberar sus notas balsámicas y picantes.",
            ),
            StepSeed(
                "CREMA",
                "Fuera del fuego",
                "En un cuenco, mezcle el Pecorino con cucharadas de agua de pasta almidonada "
                "templada hasta formar una pasta cremosa sin grumos.",
            ),
            StepSeed(
                "MANTECATURA",
                "Sartén templada · 2 min",
                "Vierta la pasta al dente en la sartén de pimienta y ligue vigorosamente con la "
                "crema de pecorino manteniendo la temperatura por debajo de 65°C.",
            ),
        ),
    ),
    RecipeSeed(
        slug="pollo-asado-limon-romero",
        title="Pollo asado al limón y romero",
        description=(
            "Piezas de pollo de campo doradas al horno con gajos confitados de limón Meyer, "
            "dientes enteros de ajo asado y ramitas frescas de romero silvestre."
        ),
        category=RecipeCategory.COMIDA,
        role=RecipeRole.COMPLETE,
        servings=4,
        prep_min=15,
        cook_min=35,
        image_url=_IMAGE
        + "AB6AXuD8Ml_LzbfsT6oT4f-Qe0sgVoByVK1xAaGFq3J4f0W7WwTedMtWK4mF8aNLZH1LQcKb7wkwG9wxR8-DhjgAWnDLEXOAISJg78Ml8_DiPa2ppva8aSLMzzxM3zN-9h5SmWBjYQxBVBDqHZvL8svDCpz1Ut3a3-_ZjvYpLesOujyJFRRAziBJSTVoKke6V8vtXfBoLBxNuAmSXy22IzpBX6sl8o6ehNTSZZdA9y6CcS6JCIOHlwEeEU1u",
        tags=("Pollo", "Horno", "Aromático"),
        groups=(
            GroupSeed(
                "Proteína Principal",
                (
                    _line("pollo con piel", 800, "g", "cuartos traseros y pechuga, de pastoreo"),
                    _line("aceite de oliva", 30, "ml", "virgen extra"),
                ),
            ),
            GroupSeed(
                "Marinada Cítrica & Aromas",
                (
                    _line("limón amarillo", 2, "pieza", "Meyer, cortado en cuartos"),
                    _line("romero fresco", 4, "rama"),
                    _line("ajo", 1, "cabeza", "partida a la mitad"),
                    # The mock had "Sal kosher y pimienta negra, 8 g"; split into its two parts.
                    _line("sal", 6, "g", "kosher"),
                    _line("pimienta negra", 2, "g", "molida"),
                ),
            ),
        ),
        steps=(
            StepSeed(
                "MARINADO",
                "Ambiente · 15 min",
                "Frote las piezas de pollo con el aceite de oliva, jugo de un limón, sal y "
                "pimienta. Disponga en bandeja cerámica con los ajos y el romero.",
            ),
            StepSeed(
                "HORNEADO",
                "Horno 200°C · 35 min",
                "Hornee hasta que la piel quede crujiente y dorada, y la temperatura interna del "
                "muslo alcance los 74°C sin perder jugosidad.",
            ),
        ),
    ),
    RecipeSeed(
        slug="te-frio-hibisco-cardamomo",
        title="Té frío de hibisco y cardamomo",
        description=(
            "Infusión fría astringente y floral de cálices de flor de jamaica (hibisco) con "
            "vainas de cardamomo verde machacadas y rodajas deshidratadas de naranja roja."
        ),
        category=RecipeCategory.BEBIDA,
        role=RecipeRole.COMPLETE,
        servings=3,
        prep_min=5,
        cook_min=5,
        image_url=_IMAGE
        + "AB6AXuA6UT-BMiFWkRRlofRSNRbtgiRpj0lbLwACPNLPAWm-JtJ913LAPz0r-nA44FJ7HTL6Bg9y--ua_QR-B4wagKzdnXb6BFRThtD1sa2U2mfZJQDZhjZ1-rWnhUJe_vJPTp1OzI_i74p78X6_Y_1YJrNgPIoOAijjMWtegiQ1siW9ivwLIWYrqQUgvUmFHD3Rff_Yzep5DsuBV12XAFf99u_OEPe5ZXYZR3P7mO7mxRFiT5BZ8MgHE-XM",
        tags=("Bebidas", "SinAzúcar", "Refrescante"),
        groups=(
            GroupSeed(
                "Infusión Base",
                (
                    # The flowers are strained out (step 2); only the infusion is drunk.
                    _line("flor de jamaica", 35, "g", "seca", discarded=True),
                    _line("cardamomo", 5, "vaina", "verde, machacada"),
                    _line("agua", 750, "ml", "mineral"),
                ),
            ),
            GroupSeed(
                "Servicio & Hielo",
                (
                    _line("hielo", 6, "cubo"),
                    _line("naranja deshidratada", 3, "rodaja", "naranja roja"),
                ),
            ),
        ),
        steps=(
            StepSeed(
                "EXTRACCIÓN",
                "Fuego medio · 5 min",
                "Hierva el hibisco junto al cardamomo en 750 ml de agua durante 5 minutos. Deje "
                "reposar hasta enfriar por completo.",
            ),
            StepSeed(
                "SERVICIO",
                "Vaso alto con hielo",
                "Filtre sobre vasos con hielo abundante y termine con la rodaja de naranja "
                "deshidratada para aromática cítrica.",
            ),
        ),
    ),
)
