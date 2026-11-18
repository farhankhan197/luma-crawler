"""Seed Luma categories, launch pages, page mappings and neutral templates.

Idempotent: existing rows and user edits are left alone. Use ``--dry-run`` to
print what would be created without writing.
"""
from django.core.management.base import BaseCommand

from accounts.models import InstagramPage
from lumacrawl.models import Category, PageCategory, RoutingConfig, Template

# Slugs found on Luma's discover pages. Names and keywords are editable in the
# UI; `is_launch` marks the owner's two launch categories.
CATEGORY_CATALOG = [
    ("tech", "Tech", ["tech", "technology", "startup", "software", "developer", "coding", "robot", "data", "cloud", "cyber", "saas", "product"], ["#TechEvents", "#IndiaTech"], True),
    ("ai", "AI", ["ai", "artificial intelligence", "machine learning", "ml", "llm", "genai", "agents", "prompt"], ["#AI", "#GenAI"], True),
    ("cooking", "Food & Drink", ["cooking", "food", "drink", "chef", "recipe", "baking", "brunch", "dinner", "coffee", "chai", "culinary", "tasting", "cuisine", "restaurant", "cocktail"], ["#FoodEvents", "#Cooking", "#IndiaFood"], True),
    ("food-and-drink", "Food & Drink", ["cooking", "food", "drink", "chef", "recipe", "baking", "brunch", "dinner", "coffee", "chai", "culinary", "tasting", "cuisine", "restaurant", "cocktail"], ["#FoodEvents", "#Cooking", "#IndiaFood"], True),
    ("art", "Art", ["art", "gallery", "painting", "illustration", "design", "craft"], ["#ArtEvents", "#IndiaArt"], False),
    ("business", "Business", ["business", "entrepreneur", "founder", "sales", "marketing", "finance"], ["#BusinessEvents"], False),
    ("career", "Career", ["career", "job", "hiring", "resume", "interview", "networking"], ["#CareerGrowth"], False),
    ("climate", "Climate", ["climate", "sustainability", "environment", "green", "carbon"], ["#ClimateAction"], False),
    ("community", "Community", ["community", "meetup", "gathering", "volunteer", "social"], ["#Community"], False),
    ("crypto", "Crypto", ["crypto", "web3", "blockchain", "bitcoin", "defi"], ["#CryptoIndia"], False),
    ("culture", "Culture", ["culture", "heritage", "language", "poetry", "storytelling"], ["#Culture"], False),
    ("dance", "Dance", ["dance", "salsa", "bachata", "hip hop", "ballet"], ["#DanceEvents"], False),
    ("education", "Education", ["education", "workshop", "class", "course", "learning", "lecture"], ["#Learning"], False),
    ("fashion", "Fashion", ["fashion", "style", "designer", "couture", "sustainable fashion"], ["#Fashion"], False),
    ("film", "Film", ["film", "cinema", "screening", "movie", "documentary"], ["#FilmEvents"], False),
    ("fitness", "Fitness", ["fitness", "run", "yoga", "gym", "workout", "cycling", "sports"], ["#FitnessIndia"], False),
    ("gaming", "Gaming", ["gaming", "esports", "game", "console", "board game"], ["#Gaming"], False),
    ("health", "Health", ["health", "mental health", "wellbeing", "therapy", "medical"], ["#Health"], False),
    ("music", "Music", ["music", "concert", "band", "dj", "live music", "gig"], ["#MusicEvents"], False),
    ("networking", "Networking", ["networking", "meetup", "founders", "professionals"], ["#Networking"], False),
    ("nightlife", "Nightlife", ["nightlife", "party", "club", "bar", "afterparty"], ["#Nightlife"], False),
    ("outdoors", "Outdoors", ["outdoors", "hike", "trek", "camp", "nature", "cycling"], ["#Outdoors"], False),
    ("science", "Science", ["science", "research", "space", "biology", "physics"], ["#Science"], False),
    ("social-impact", "Social Impact", ["social impact", "ngo", "charity", "nonprofit", "impact"], ["#SocialImpact"], False),
    ("sports", "Sports", ["sports", "cricket", "football", "tennis", "badminton", "tournament"], ["#Sports"], False),
    ("travel", "Travel", ["travel", "trip", "tour", "backpacking", "weekend getaway"], ["#Travel"], False),
    ("wellness", "Wellness", ["wellness", "meditation", "mindfulness", "healing", "self care"], ["#Wellness"], False),
    ("writing", "Writing", ["writing", "author", "book", "journaling", "poetry"], ["#Writing"], False),
]

LAUNCH_PAGES = [
    {
        "name": "Tech Events (placeholder)",
        "slug": "tech-events-placeholder",
        "categories": ["tech", "ai"],
        "accent": "#38bdf8",
        "background": "#0b1220",
        "hashtags": ["#TechEvents", "#IndiaTech", "#AI"],
        "eyebrow": "INDIA TECH EVENTS",
    },
    {
        "name": "Cooking Events (placeholder)",
        "slug": "cooking-events-placeholder",
        "categories": ["cooking", "food-and-drink"],
        "accent": "#fbbf24",
        "background": "#1c1207",
        "hashtags": ["#FoodEvents", "#Cooking", "#IndiaFood"],
        "eyebrow": "INDIA FOOD EVENTS",
    },
]


def default_image_template(accent, background, eyebrow):
    return {
        "accent": accent,
        "background": background,
        "eyebrow": eyebrow,
        "html": (
            "<div class='poster'>"
            "<div class='orb orb-a'></div><div class='orb orb-b'></div>"
            "<p class='eyebrow'>{eyebrow}</p>"
            "<h1 class='title'>{title}</h1>"
            "<p class='meta'>{date} &middot; {time}</p>"
            "<p class='meta'>{city}{venue_line}</p>"
            "<p class='credit'>Hosted by {host}</p>"
            "<p class='link'>Full details on Luma &middot; luma.com</p>"
            "</div>"
        ),
        "css": (
            "*{box-sizing:border-box}html,body{margin:0;width:1080px;height:1350px;overflow:hidden;}"
            ".poster{position:relative;width:1080px;height:1350px;padding:90px;color:#f8fafc;"
            "background:{background};display:flex;flex-direction:column;justify-content:flex-end;"
            "font-family:'NotoSans','NotoSansDevanagari',sans-serif;}"
            ".orb{position:absolute;border-radius:50%;filter:blur(2px);opacity:.85;}"
            ".orb-a{width:520px;height:520px;right:-120px;top:-140px;background:{accent};opacity:.22;}"
            ".orb-b{width:300px;height:300px;left:-90px;top:420px;background:{accent};opacity:.14;}"
            ".eyebrow{position:absolute;top:92px;left:90px;margin:0;letter-spacing:.18em;"
            "font-size:28px;font-weight:700;color:{accent};}"
            ".title{margin:0 0 34px;font-size:86px;line-height:1.06;font-weight:700;"
            "overflow-wrap:anywhere;max-height:560px;}"
            ".meta{margin:0 0 10px;font-size:34px;line-height:1.35;color:#e2e8f0;}"
            ".credit{margin:40px 0 8px;font-size:30px;color:#e2e8f0;}"
            ".link{margin:0;font-size:26px;letter-spacing:.04em;color:{accent};font-weight:700;}"
        ),
    }


def default_caption_template(hashtags):
    return {
        "body": (
            "{title}\n\n{date} · {time}\n{city}{venue_line}\n\n"
            "Hosted by {host}\n\n"
            "Event details and updates: {link}\n\n{hashtags}"
        ),
        "hashtags": hashtags,
        "alt": (
            "Poster for {title}. {date} at {time}, {city}. Hosted by {host}. "
            "Full details on Luma."
        ),
    }


class Command(BaseCommand):
    help = "Seed Luma categories, launch placeholder pages and neutral templates."

    def add_arguments(self, parser):
        parser.add_argument(
            "--dry-run", action="store_true",
            help="Print what would be created without writing.",
        )

    def handle(self, *args, **options):
        dry_run = options["dry_run"]
        created = {"categories": 0, "pages": 0, "links": 0, "templates": 0}
        existing_categories = {c.slug: c for c in Category.objects.all()}
        planned_pages = []

        for slug, name, keywords, hashtags, launch in CATEGORY_CATALOG:
            if slug in existing_categories:
                continue
            created["categories"] += 1
            self.stdout.write(f"category: {name} ({slug}) launch={launch}")
            if not dry_run:
                existing_categories[slug] = Category.objects.create(
                    slug=slug, name=name, keywords=keywords, hashtags=hashtags,
                    is_launch=launch,
                )

        for spec in LAUNCH_PAGES:
            page = InstagramPage.objects.filter(slug=spec["slug"]).first()
            if page is None:
                created["pages"] += 1
                self.stdout.write(f"page: {spec['name']} ({spec['slug']})")
                if not dry_run:
                    page = InstagramPage.objects.create(
                        name=spec["name"], slug=spec["slug"],
                        status=InstagramPage.STATUS_PRACTICE,
                        geography=["IN"],
                    )
            if page is not None:
                planned_pages.append((page, spec))

        if not dry_run:
            for page, spec in planned_pages:
                for slug in spec["categories"]:
                    category = Category.objects.filter(slug=slug).first()
                    if category is None:
                        continue
                    _, was_created = PageCategory.objects.get_or_create(page=page, category=category)
                    created["links"] += int(was_created)
                for kind in (Template.KIND_IMAGE, Template.KIND_CAPTION):
                    if page.templates.filter(kind=kind, is_active=True).exists():
                        continue
                    created["templates"] += 1
                    if kind == Template.KIND_IMAGE:
                        definition = default_image_template(spec["accent"], spec["background"], spec["eyebrow"])
                    else:
                        definition = default_caption_template(spec["hashtags"])
                    Template.objects.create(page=page, kind=kind, definition=definition, is_active=True)

        if not dry_run:
            RoutingConfig.load()
        summary = (
            f"Created {created['categories']} categories, {created['pages']} pages, "
            f"{created['links']} page-category links, {created['templates']} templates."
        )
        self.stdout.write(self.style.SUCCESS(summary) if not dry_run else self.style.WARNING(
            f"Dry run: {summary} Re-run without --dry-run to write."
        ))
        if dry_run:
            self.stdout.write("Routing configuration would be created if missing.")
