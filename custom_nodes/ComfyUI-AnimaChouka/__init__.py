# -*- coding: utf-8 -*-
"""Anima 抽卡节点（白名单版）：按 Danbooru 分类只保留安全类别。

安装位置: <ComfyUI>/custom_nodes/ComfyUI-AnimaChouka/
词库查找顺序:
1. 环境变量 ANIMA_CHOUKA_LISTS_DIR
2. 同级插件目录 <custom_nodes>/ComfyUI-Raffle/lists
3. 当前节点目录 <ComfyUI-AnimaChouka>/lists
"""
import os
import random
import re


def _resolve_lists_dir():
    """按优先级解析 Danbooru 词库目录，确保跨机器可移植。"""
    env_dir = os.environ.get("ANIMA_CHOUKA_LISTS_DIR", "").strip()
    if env_dir and os.path.isdir(env_dir):
        return env_dir

    node_dir = os.path.dirname(os.path.abspath(__file__))
    custom_nodes_dir = os.path.dirname(node_dir)
    candidates = [
        os.path.join(custom_nodes_dir, "ComfyUI-Raffle", "lists"),
        os.path.join(node_dir, "lists"),
    ]
    for path in candidates:
        if os.path.isdir(path):
            return path
    return candidates[0]


def _get_list_file(filename):
    lists_dir = _resolve_lists_dir()
    filepath = os.path.join(lists_dir, filename)
    if not os.path.isfile(filepath):
        raise FileNotFoundError(
            f"[AnimaChouka] 未找到词库文件: {filepath}。"
            "请先安装 ComfyUI-Raffle（确保其 lists 目录包含 taglists-general.txt 与 categorized_tags.txt），"
            "或将该目录路径配置到环境变量 ANIMA_CHOUKA_LISTS_DIR，或将词库文件放入当前节点下的 lists/ 目录。"
        )
    return filepath

DEFAULT_IDENTITY = ("gemini_cat, 1girl, solo, cat ears, cat tail, long blue-purple gradient hair, "
                    "heterochromia, one gold eye and one magenta eye, gold star hair ornament")

DEFAULT_STYLE = ("multi-tone shading, thin brown outlines, "
                 "crisp sharp shadow edge on skin, gentle blurred shadow edges on fabric, "
                 "soft gradient transition between colors, clean structure lines on clothing folds, "
                 "muted low-saturation colors, pastel tones, "
                 "detailed environmental background, scene fills the frame, cinematic composition")

DEFAULT_NEG = ("worst quality, low quality, bad anatomy, deformed, bad hands, extra limbs, watermark, text, "
               "title, subtitle, caption, lettering, english text, chinese text, logo, signature, "
               "speech bubble, comic panel text, credits, typography, word, writing, "
               "furry, anthro, animal face, muzzle, snout, fur, beast, "
               "flying car, flying cars, hovering vehicle, "
               "pointy ears, elf ears, elf, pointed ears, "
               "3D, realistic, render, shiny skin, glossy skin, bloom, heavy gradient, "
               "saturated, vivid, oversaturated, neon colors, posterized, color banding, "
               "dense hatching, busy fabric detail, cluttered clothing lines, lines on skin, "
               "hard-edged shadow on clothes, simple background, white background, blank background, "
               "empty background, border, frame, picture frame, flat backdrop")

DEFAULT_ARTISTS = "tantanmen72|tantanmen72|@konya karasue|@konya karasue"

# 质量词（参考原版抽卡工作流）
QUALITY_WORDS = ("masterpiece, best quality, amazing quality, very aesthetic, "
                 "extremely detailed, very detailed, absurdres, newest, highres, "
                 "score_9, score_8, year 2025")

# 只保留这些 Danbooru 类别（服装/动作/场景/道具/表情/构图/光照）
ALLOWED_CATS = {
    'clothes_and_accessories', 'background_objects', 'standard_physical_descriptors',
    'actions', 'poses', 'one_handed_character_items', 'two_handed_character_items',
    'physical_locations', 'expressions_and_mental_state', 'thematic_settings',
    'specific_garment_interactions', 'female_physical_descriptors', 'holding_small_items',
    'holding_large_items', 'lighting_and_vfx', 'special_backgrounds',
    'gaze_direction_and_eye_contact', 'camera_angle_perspective',
    'camera_focus_subject', 'camera_framing_composition', 'generic_clothing_interactions',
    # 配色与装饰（保留，温和增强）；
    # artstyle_technique 已移除：chibi/oekaki 等会让画风突变、发油
    'color_scheme', 'abstract_symbols',
}

# 尺寸池（SDXL 常用比例，16 的倍数）
SIZE_POOL = [
    (1024, 1024),   # 方形
    (832, 1216),    # 竖版 2:3
    (1216, 832),    # 横版 3:2
    (896, 1152),    # 竖版 3:4
    (1152, 896),    # 横版 4:3
    (768, 1344),    # 长竖
    (1344, 768),    # 长横
]

# 画风池（只含画风，色调由 TONE_POOLS 单独控制）
MULTI_TONE_VARIANTS = ['multi_tone', 'multi_tone_warm', 'multi_tone_cool']
# 随机风格池（不含三个 manual 色调）
OTHER_STYLES = ['anime_cel', 'painterly', 'watercolor', 'retro90s', 'minimal', 'dark_drama', 'ink_wash']

# 色调池（独立于画风）：只描述整体调色板，不带光照/时间词。
# 时间与天气由 TIME_POOL / WEATHER_POOL 单独控制，混在一起会出现正午+冷月光这类自相矛盾。
TONE_POOLS = {
    'muted': 'muted low-saturation palette, pastel tones, soft pale colors',
    'warm': 'warm-leaning palette, warm hues dominant, amber and orange accents',
    'cool': 'cool-leaning palette, cool hues dominant, teal and silver accents',
    'natural': 'balanced natural palette, subtle color gradation, true to life hues',
}
TONE_VARIANTS = ['muted', 'warm', 'cool', 'natural']

STYLE_POOLS = {
    'multi_tone': (
        "multi-tone shading, thin brown outlines, crisp sharp shadow edge on skin, "
        "gentle blurred shadow edges on fabric, soft gradient transition between colors, "
        "clean structure lines on clothing folds, "
        "detailed environmental background, scene fills the frame, cinematic composition"
    ),
    'multi_tone_warm': (
        "multi-tone shading, thin brown outlines, crisp sharp shadow edge on skin, "
        "gentle blurred shadow edges on fabric, soft gradient transition between colors, "
        "warm-tinted shadow colors, warm highlights, "
        "clean structure lines on clothing folds, "
        "detailed environmental background, scene fills the frame, cinematic composition"
    ),
    'multi_tone_cool': (
        "multi-tone shading, thin brown outlines, crisp sharp shadow edge on skin, "
        "gentle blurred shadow edges on fabric, soft gradient transition between colors, "
        "cool-tinted shadow colors, cool highlights, "
        "clean structure lines on clothing folds, "
        "detailed environmental background, scene fills the frame, cinematic composition"
    ),
    'anime_cel': (
        "anime coloring, cel shading, hard shading edges, bold black outline, "
        "high contrast lighting, saturated anime colors, flat color blocks, "
        "dramatic rim light, clean sharp lineart, 2d illustration"
    ),
    'painterly': (
        "painterly style, visible brush strokes, oil painting texture, thick impasto, "
        "rich color blending, soft edges, artistic rendering, atmospheric lighting, "
        "expressive brushwork, fine art illustration"
    ),
    'watercolor': (
        "watercolor painting, wet on wet blending, soft color bleeding, translucent washes, "
        "paper texture, delicate ink lineart, gentle gradients, airy atmosphere, "
        "light pastel palette, traditional media"
    ),
    'retro90s': (
        "retro anime style, 1990s anime aesthetic, cel shaded, grain texture, "
        "muted vintage colors, film grain, bold shadows, nostalgic atmosphere, "
        "classic ova style, defined lineart"
    ),
    'minimal': (
        "minimalist illustration, limited color palette, large flat color areas, "
        "simple bold shapes, generous negative space, graphic design feel, "
        "clean vector-like edges, poster art style"
    ),
    'dark_drama': (
        "dark dramatic lighting, chiaroscuro, deep shadows, moody atmosphere, "
        "selective highlights, cinematic color grading, desaturated with accent colors, "
        "tenebrism, theatrical composition"
    ),
    'ink_wash': (
        "ink wash painting, sumi-e style, monochrome with subtle color accents, "
        "expressive ink strokes, paper grain, traditional japanese aesthetic, "
        "negative space, brush texture"
    ),
}

# 姿势池（解决默认站姿问题）
POSE_MODES = {
    'standing': [
        'standing', 'standing on one leg', 'leaning against wall',
        'standing with hands behind back', 'contrapposto',
    ],
    'sitting': [
        'sitting', 'sitting on floor', 'sitting on chair', 'seiza',
        'wariza', 'crossed legs', 'hugging own legs', 'indian style',
        'sitting on windowsill', 'sitting on bed',
    ],
    'lying': [
        'lying', 'lying on side', 'lying on back', 'lying on stomach',
        'on stomach', 'lying on bed', 'sprawled',
    ],
    'dynamic': [
        'crouching', 'squatting', 'jumping', 'running', 'walking',
        'leaning forward', 'stretching', 'falling', 'dancing',
    ],
}

# 场景模式池（解决 taglist 偏奇幻的问题）
# 抽到这些场景/tag 时，才追加建筑优化词（避免森林、海边等场景被硬塞建筑）
BUILDING_HINTS = (
    'city', 'cityscape', 'urban', 'downtown', 'metropolis', 'skyline',
    'skyscraper', 'highrise', 'high-rise', 'high rise', 'building', 'tower',
    'architecture', 'rooftop', 'balcony', 'apartment', 'office', 'street',
    'bridge', 'overpass', 'highway', 'mall', 'plaza', 'crosswalk',
)

MAX_SIDE = 2048   # 2K 直出的长边上限（再大容易出黑边）

BUILDING_BOOST = (
    'curtain wall glass facade, large glass panels, ribbon windows, '
    'horizontal window bands, office tower, modern highrise, '
    'glass windows with strong reflections, sky and clouds reflected in windows, '
    'bright sun highlights on glass, varied window brightness, glossy specular glass'
)

SCENE_POOLS = {
    'modern': [
        "modern city street", "cafe interior", "convenience store aisle", "classroom with windows",
        "office room", "modern apartment room", "subway station platform", "neon city at night",
        "shopping mall", "train interior", "rooftop at night", "cozy bedroom",
        "university campus", "park bench in modern city", "photo studio", "balcony overlooking city",
        "cafe interior with wooden tables", "cozy bookstore with tall shelves",
        "bakery with bread display", "flower shop interior", "ramen shop interior",
        "sushi restaurant interior", "retro kissaten coffee shop", "ice cream parlor interior",
        "patisserie with cake display", "matcha tea house interior",
        "library with tall bookshelves", "museum gallery hall", "art studio with easels",
        "music room with piano", "gymnasium interior", "indoor swimming pool",
        "hotel lobby with chandelier", "airport terminal with big windows",
        "hospital hallway", "office cubicle", "computer lab", "science classroom",
        "laundromat interior", "karaoke room with neon lights", "arcade interior",
        "moving train interior with window light", "kitchen with morning light",
        "bathroom with steam", "attic room with slanted ceiling",
        "basement workshop", "greenhouse with plants", "aquarium interior",
        "game room with consoles", "walk-in closet with clothes",
        "study room with books", "tatami room with low table",
        "shrine interior with offerings", "temple hall with incense smoke",
        "school hallway with lockers", "school rooftop with railing",
        "school gymnasium with wooden floor", "school festival classroom",
        "university lecture hall", "school playground with cherry trees",
        "hospital room with white curtain", "hospital corridor at night",
        "airport departure lounge", "train station platform at night",
        "airplane cabin window view", "bus interior with seats",
        "subway train interior", "taxi interior at night",
        "department store interior", "theater stage with red curtain",
        "movie theater interior", "concert hall with seats",
        "wedding chapel interior", "church interior with stained glass",
        "gym with exercise equipment", "indoor swimming pool lane",
        "indoor tennis court", "library reading room",
        "planetarium dome interior", "public bath with wooden tubs",
        "sauna room with wooden benches", "dressing room with mirrors",
        "recording studio with microphones", "radio booth interior",
        "police station interior", "courtroom interior",
    ],
    'scifi': [
        "space station interior", "spaceship cockpit", "sci-fi corridor",
        "futuristic city skyline", "cyberpunk alley with holograms", "laboratory",
        "observation deck with stars", "planet surface with two moons", "nebula background",
        "space elevator", "orbital ring view of earth", "cryo sleep chamber",
        "sci-fi server room", "asteroid mining base", "zero gravity room",
        "starry night sky with milky way", "deep space with colorful nebula",
        "galaxy spiral in the night sky", "cosmic starfield",
        "aurora borealis over a snowy landscape", "meteor shower in the night sky",
        "floating in outer space with earth below", "observatory dome under a starry sky",
        "alien planet with a ringed planet in the sky", "comet passing through the sky",
        "planetarium interior", "moon surface with earth in the distance",
        "space station window view of stars", "satellite orbit with earth and stars",
        "cosmic void with distant galaxies", "binary stars over an alien desert",
        "shooting stars over a quiet field", "star trails across the sky",
        "nebula clouds visible through a window", "space elevator platform under the stars",
        "colossal megastructure towering into the clouds", "giant ringworld spanning the sky",
        "massive orbital station above the planet", "brutalist megastructure city",
        "endless arcology interior with layered levels", "dyson sphere fragment in space",
        "floating city platform above the clouds", "giant monolith in a desert",
        "immense space elevator cable rising into orbit", "vast underground megacity",
        "colossal statue overlooking a ruined city", "enormous generation ship interior",
        "cyberpunk city street with neon signs", "crowded cyberpunk market at night",
        "rain-soaked cyberpunk alley", "neon-lit ramen stall in a cyberpunk street",
        "cyberpunk rooftop overlooking a neon city", "underground cyberpunk club",
        "holographic billboards towering over the street", "cyberpunk apartment with neon window light",
        "noodle shop under neon signs", "cyberpunk street with flying drones",
        "high tech laboratory in a cyberpunk building", "cyberpunk subway station",
        "neon-drenched marketplace", "cyberpunk alley with steam and cables",
        "street food stall in a cyberpunk city", "cyberpunk bridge with neon railings",
        "abandoned cyberpunk factory", "cyberpunk cityscape at night with rain",
        "neon signs reflecting on wet pavement", "cyberpunk bar with holographic dancers",
        "towering neon signs in a narrow street", "cyberpunk slum with hanging cables",
        "underground cavern city", "abandoned space station corridor",
        "derelict spaceship interior", "post apocalyptic ruined city",
        "radiated wasteland with ruins", "overgrown post apocalyptic street",
        "underwater research facility", "moon base interior",
        "mars colony dome interior", "space elevator atrium",
        "deserted factory floor with machinery", "rusty industrial pipes",
    ],
    'fantasy': [
        "medieval castle hall", "fantasy tavern", "enchanted forest",
        "wizard tower interior", "ancient ruins", "crystal cave", "floating islands",
        "ancient stone ruins in a jungle", "overgrown temple ruins",
        "broken marble columns in a field", "standing stone circle",
        "ancient pyramid in the desert", "buried ruins revealed in the sand",
        "crumbling stone temple interior", "ancient wall covered in vines",
        "sunken ruins underwater", "ancient underground tomb",
        "colossal ancient statue in a clearing", "ancient observatory ruins",
        "ancient underwater city", "worn stone steps leading up",
        "ancient carved stone doorway", "mysterious ruins under a red sky",
        "ancient altar under a giant tree", "ruins with glowing runes",
        "floating ancient ruins in the sky", "forgotten underground civilization",
        "ancient giant stone head buried in jungle", "collapsed ancient bridge",
        "mystic temple entrance between two statues", "sunken temple in a lake",
        "candy land with sweets", "dreamlike floating islands",
        "cloud kingdom above the sky", "magic academy library",
        "dragon lair with treasure", "fairy forest with glowing mushrooms",
        "ice palace interior", "volcano temple interior",
        "enchanted meadow with glowing flowers", "witch hut in a dark forest",
        "giant tree house village", "crystal bridge over a chasm",
    ],
    'nature': [
        "sandy beach with ocean waves", "rocky seashore with cliffs", "seaside pier at sunset",
        "quiet lake reflecting mountains", "mountain peak above clouds", "deep forest with sunbeams",
        "bamboo forest path", "flower field in full bloom", "green meadow with wildflowers",
        "riverside with willow trees", "waterfall in a gorge", "desert dunes at golden hour",
        "snowy mountain trail", "hot spring in the mountains", "coastal road along the sea",
        "island beach with palm trees", "cherry blossom park", "lavender field",
        "field of sunflowers", "cliff overlooking the ocean", "forest clearing with moss",
        "lakeside cabin in the woods", "grassland under big sky", "coral reef underwater",
        "golden wheat field under blue sky", "endless wheat field swaying in the wind",
        "wheat field with a distant windmill", "traditional windmill on a green hill",
        "windmill beside a canal with tulips", "lakeside with a small wooden rowboat",
        "fishing boat on a calm sea", "sailboat on the open ocean", "small boat drifting on a river",
        "windmill field with sunflowers", "countryside road through wheat fields",
        "outdoor hot spring with steam", "mountain stream with smooth rocks",
        "autumn forest with red leaves", "fallen autumn leaves covering the path",
        "snowy pine forest", "frozen lake with ice cracks", "field of wild flowers at sunset",
        "underwater scene with light rays", "full moon over a calm lake",
        "starry sky above a meadow", "cloudy sky over rolling hills",
        "tall grass field in the wind", "bamboo grove with dappled light",
        "moss covered rocks in a stream", "hidden waterfall with mist",
        "vast wasteland under a pale sky", "barren rocky landscape",
        "endless salt flat with cracked ground", "dry cracked desert ground",
        "red rock canyon with layered walls", "deep canyon with a river far below",
        "swamp with dead trees and mist", "misty marshland with reeds",
        "frozen tundra under a clear sky", "broken ice field with dark water",
        "volcanic landscape with flowing lava", "barren volcanic crater",
        "abandoned stone ruins overgrown with vines", "collapsed ruins in a field",
        "overgrown ruined city swallowed by plants", "deserted island with a shipwreck",
        "lunar barren landscape with craters", "wind-swept grassland plain",
        "dusty badlands with strange rock formations", "dry riverbed in a desert",
        "snowstorm over a frozen plain", "glacier edge with blue ice",
        "wilderness trail through dense pines", "lonely tree on a barren hill",
        "wide open prairie under a big sky", "flat grassland stretching to the horizon",
        "red mesa butte landscape at sunset", "cattle ranch with wooden fences",
        "horse grazing near a fence at dawn", "campfire under a starry night sky",
        "dusty wagon trail across the prairie", "canyon with a lone rider silhouette",
        "rolling hills of dry golden grass", "wind blowing through tall dry grass",
        "bison herd on the open plain", "rocky gulch with a dry creek bed",
        "cherry blossom tunnel", "maple trees in autumn colors",
        "bamboo forest covered in snow", "sunflower field at noon",
        "lily pond with floating leaves", "wildflower meadow at dawn",
        "tropical rainforest with mist", "mangrove swamp with roots",
        "coral reef with clear turquoise water", "kelp forest underwater",
        "shipwreck on the ocean floor", "underwater cave with light beams",
        "sea of clouds above mountains", "floating island with waterfall",
        "geyser field with rising steam", "salt lake mirror reflection",
        "lightning storm over a plain", "double rainbow over a valley",
        "eclipse sky with dark sun", "meteor impact crater",
        "frozen waterfall in winter", "mossy gorge with a river",
        "fireflies in a summer meadow", "morning mist over a lake",
    ],
    'urban_outdoor': [
        "busy japanese shopping street", "narrow european alley", "rooftop garden overlooking city",
        "river bank promenade", "city park with fountain", "outdoor market stalls",
        "night street with neon signs", "train platform at dusk", "bridge over a river",
        "shopping arcade with glass roof", "quiet residential street", "suburban house front yard",
        "school rooftop with fence", "stadium seating", "amusement park path",
        "harbor with boats", "old town square", "skyline from a viewpoint",
        "harbor with fishing boats and seagulls", "ferry boat on the river",
        "marina with sailboats", "wooden pier with moored boats",
        "riverside town with small boats", "village with a water mill",
        "cityscape at dusk with lit windows", "old architecture with stone arches",
        "covered walkway with columns", "stone bridge over a canal",
        "street cafe with outdoor seating", "lighthouse on a rocky coast",
        "traditional japanese street with lanterns", "public bath entrance with noren curtain",
        "shrine path lined with torii gates", "aquarium tunnel with fish",
        "rooftop pool overlooking the city", "botanical garden greenhouse",
        "bakery with bread display window", "cozy bookstore with tall shelves",
        "flower shop with bouquets outside", "convenience store at night",
        "ramen shop with noren curtain", "izakaya with red lanterns",
        "sushi restaurant counter", "kissaten retro coffee shop",
        "ice cream parlor", "patisserie with cake display",
        "matcha tea house", "street food stall with steam",
        "fish market stall with ice", "fruit stand with colorful produce",
        "pharmacy storefront", "laundromat with washing machines",
        "retro arcade with glowing machines", "karaoke room with neon lights",
        "stationery shop with notebooks", "toy store window display",
        "barbershop with striped pole", "tailor shop with fabric rolls",
        "dusty western town with wooden buildings", "saloon interior with wooden bar",
        "western street with swinging doors", "abandoned mining town in the desert",
        "porch of a wooden house with a rocking chair", "general store in a western town",
        "wooden boardwalk with hitching posts", "desert town at high noon",
        "japanese festival street with food stalls", "shrine with paper lanterns",
        "japanese garden with koi pond", "onsen town with steam",
        "chinese garden with pavilions", "chinese palace courtyard",
        "chinese water town with stone bridges", "great wall winding over hills",
        "christmas market with string lights", "new year street with decorations",
        "fireworks festival by the river", "lantern festival street",
        "old town alley with cafes", "european plaza with a fountain",
        "venice canal with a gondola", "paris street with cafe tables",
        "london street with red phone booth", "santorini white houses on a cliff",
        "row of shop fronts facing the street", "storefronts lined along a street",
        "shops across the street viewed head-on", "row of vending machines",
        "line of street stalls side by side", "shop windows lined along a wall",
        "fence running along a street", "row of parked bicycles",
    ],
}

# 天气池（每次随机，独立于场景）
WEATHER_POOL = [
    "clear sky", "sunny day", "partly cloudy", "overcast sky", "cloudy sky",
    "light rain", "rainy day", "heavy rain", "thunderstorm", "drizzle",
    "snowy day", "light snow", "snowfall", "foggy", "misty morning",
    "hazy", "windy", "stormy", "after rain", "wet ground reflections",
]

# 时间池（独立随机）
TIME_POOL = [
    "morning", "early morning", "noon", "afternoon", "late afternoon",
    "golden hour", "sunset", "dusk", "twilight", "blue hour",
    "evening", "night", "late night", "midnight", "dawn", "daytime",
]

# 夜间强化词（当时间词是夜晚时追加，压暗画面）
NIGHT_WORDS = ('night', 'midnight', 'evening', 'dusk', 'twilight', 'blue hour')
NIGHT_BOOST = (
    "dark night, night sky, moonlight, low key lighting, dim ambient light, "
    "dark shadows, deep darkness, night atmosphere"
)
# 夜间时追加到负面的排亮词
NIGHT_NEG = "bright day, daylight, sunlight, sunlit, overexposed, washed out, high key lighting, bright background"
# 白天强化词（与夜间互斥）
DAY_WORDS = ('morning', 'noon', 'afternoon', 'daytime', 'golden hour', 'sunset', 'dawn')
DAY_BOOST = "daylight, soft sunlight, even illumination"

# 已经足够亮的场景/天气：再叠白天强化词会过曝发白（雪地、月面、云海、沙漠等）
BRIGHT_SCENE_HINTS = (
    'snow', 'ice', 'icy', 'glacier', 'frozen', 'desert', 'dune', 'beach', 'sand',
    'cloud', 'moon surface', 'salt flat', 'salt lake', 'wheat field', 'flower field',
    'sunflower', 'lavender',
)

# 手持/身边物品池（独立随机）
ITEM_POOL = [
    "holding an umbrella", "holding a smartphone", "holding a book",
    "holding a coffee cup", "holding a flower", "holding a shopping bag",
    "holding a camera", "holding a plush toy", "holding a fan",
    "holding a paper lantern", "holding a sword", "holding a staff",
    "holding a bouquet", "holding a teacup", "holding a basket",
    "wearing headphones", "with a backpack", "with a handbag",
    "with a scarf", "eating ice cream", "drinking from a bottle",
    "reading a letter", "playing with a cat", "petting a dog",
    # 餐点/食物
    "holding a bowl of ramen", "holding a slice of cake", "holding a crepe",
    "holding a boba tea", "holding a sandwich", "holding a donut",
    "holding an ice cream cone", "holding a bento box", "holding a hot dog",
    "holding a pizza slice", "holding a macaron", "holding a taiyaki",
    "holding a popsicle", "holding a candy apple", "holding a hamburger",
    "eating a burger", "eating noodles", "drinking bubble tea",
    "holding a plate of cookies", "holding a cup of milk tea",
]

BLACKLIST = {
    'multiple_girls', 'multiple_boys', 'multiple_views', '2girls', '3girls', '4girls', '5girls',
    '6+girls', '2boys', '3boys', '4boys', '5boys', '6+boys', '1boy', '1other', 'multiple_others',
    'comic', '4koma', 'monochrome', 'greyscale', 'sepia', 'sketch', 'lineart', 'line_art',
    'watermark', 'text', 'signature', 'highres', 'absurdres', 'lowres',
    'commentary', 'translated', 'bad_anatomy', 'bad_hands',
    'masterpiece', 'best_quality', 'high_quality', 'very_aesthetic',
    # 只屏蔽「没有身体连接的手/肢体」，摸头等正常动作保留
    'disembodied_hand', 'disembodied_hands', 'disembodied_head',
    'floating_hand', 'floating_hands', 'detached_hand', 'detached_hands',
    # 与单人角色卡语义冲突，或会引入多余主体/伪影的 tag
    'kiss', 'kissing', 'muscular', 'afterimage',
    'disembodied_arm', 'extra_hand', 'hand_out_of_frame',
    # 精灵耳/尖耳（避免角色变成精灵）
    'pointy_ears', 'elf_ears', 'pointed_ears', 'elf', 'elven', 'half-elf',
    'long_pointy_ears', 'ear_elf',
    'circle', 'original', 'no_humans', 'male_focus', 'old_man', 'elderly', 'child',
    'male', 'female', '1girl', 'solo', 'looking_at_viewer',
    # 景别/视角类（由 SHOT_POOL / ANGLE_POOL 统一控制，避免冲突）
    'full_body', 'upper_body', 'cowboy_shot', 'close-up', 'closeup', 'portrait',
    'wide_shot', 'medium_shot', 'full-body',
    'from_side', 'from_behind', 'from_above', 'from_below', 'from_outside',
    'three-quarter_view', 'profile', 'dutch_angle', 'over_the_shoulder',
    'looking_back', 'looking_away', 'looking_to_the_side', 'looking_up', 'looking_down',
}

# 镜头/视角池（每次强制随机抽一个，保证角度多样）
ANGLE_POOL = [
    "from side", "from behind", "from above", "from below",
    "three-quarter view", "profile", "dutch angle", "over the shoulder",
    "from outside", "high angle", "low angle",
]

# 景别池
SHOT_POOL = [
    "full body", "cowboy shot", "upper body", "close-up",
    "wide shot", "medium shot", "portrait",
]

# 视线池（含不看向镜头）
GAZE_POOL = [
    "looking at viewer", "looking away", "looking to the side",
    "looking back", "closed eyes", "looking up", "looking down",
    "eye contact",
]

# 构图池
COMPOSITION_POOL = [
    "rule of thirds", "centered composition", "symmetric composition",
    "diagonal composition", "leading lines", "framed composition",
    "negative space", "golden ratio composition", "low horizon line",
    "high horizon line", "foreground elements", "depth layers",
    "triangle composition", "s-curve composition", "radial composition",
    "layered composition", "off-center subject", "dutch angle composition",
    "tight framing", "loose framing", "silhouette composition",
    "backlit composition", "reflection composition", "framed by arches",
    "shot from a doorway", "through-window composition", "corner composition",
    "balance composition", "asymmetrical composition", "vanishing point",
    # 正面 / 平视 / 平铺（摄影感）
    "straight-on view", "frontal view", "flat frontal composition",
    "seen from across the street", "parallel to the facade",
    "side-on view", "eye-level street view", "head-on shot",
    "flat lay composition", "linear composition", "horizontal composition",
    "film photography composition", "documentary style framing",
    "symmetrical facade view", "candid street photography",
]

# 镜头/光学池
LENS_POOL = [
    "telephoto lens", "wide angle lens", "fisheye lens",
    "macro shot", "tilt-shift", "anamorphic lens",
    "shallow depth of field", "deep focus",
    "bokeh", "lens flare", "vignetting", "chromatic aberration",
]

# 相机距离池
DISTANCE_POOL = [
    "close distance", "medium distance", "distant shot",
    "far shot", "intimate framing",
]

# 构图模式池
COMPOSITION_MODES = {
    'portrait': ['upper body', 'close-up', 'portrait', 'cowboy shot', 'face focus'],
    'scenery': [
        'extreme wide shot', 'establishing shot', 'environmental shot',
        'wide landscape shot', 'distant small figure', 'vast scenery with tiny character',
        'aerial view with small figure', 'panoramic view, figure in distance',
    ],
    'poster': [
        'graphic poster-like composition, large negative space, bold centered subject',
        'dramatic key visual framing, strong contrast, clean expansive background',
        'art print layout, bold composition, minimal elements, subtle border frame',
    ],
}


_lines_cache = None
_cat_cache = None


def _load_lines():
    global _lines_cache
    if _lines_cache is None:
        taglist_path = _get_list_file("taglists-general.txt")
        with open(taglist_path, encoding='utf-8', errors='replace') as f:
            _lines_cache = [ln.strip() for ln in f if ln.strip()]
    return _lines_cache


def _load_cats():
    global _cat_cache
    if _cat_cache is None:
        _cat_cache = {}
        category_path = _get_list_file("categorized_tags.txt")
        with open(category_path, encoding='utf-8', errors='replace') as f:
            for ln in f:
                m = re.match(r'\[([^\]]+)\]\s*(.+)', ln.strip())
                if m:
                    _cat_cache[m.group(2).strip()] = m.group(1).strip()
    return _cat_cache


_env_cache = None


def _load_env_tags():
    """从 CSV 的 physical_locations 分类加载全部环境词"""
    global _env_cache
    if _env_cache is None:
        tags = []
        try:
            category_path = _get_list_file("categorized_tags.txt")
            with open(category_path, encoding='utf-8', errors='replace') as f:
                for ln in f:
                    m = re.match(r'^\[physical_locations\]\s+(.+)$', ln.strip())
                    if m:
                        t = m.group(1).strip().replace('_', ' ')
                        if t and t not in tags:
                            tags.append(t)
        except Exception:
            pass
        _env_cache = tags
    return _env_cache


def _conflict(t):
    """与固定角色冲突的 tag：发色/瞳色/肤色/角色名格式。"""
    if re.search(r'_hair$', t) or re.search(r'_eyes$', t):
        return True
    if re.search(r'\([^)]*\)$', t):
        return True
    if t.endswith('_background') or t in ('background', 'simple_background', 'no_background'):
        return True
    # 主题色 tag（如 blue_theme）会绕过 tone_mode 随机改整体配色，与色调参数冲突
    if t.endswith('_theme'):
        return True
    if t in ('colored_skin', 'dark_skin', 'pale_skin', 'tan', 'tanned_skin'):
        return True
    return False


class AnimaChouka:
    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "seed": ("INT", {"default": 0, "min": 0, "max": 0xFFFFFFFFFFFFFFFF}),
                "artists": ("STRING", {"default": DEFAULT_ARTISTS}),
                "min_tags": ("INT", {"default": 10, "min": 1, "max": 50}),
                "max_tags": ("INT", {"default": 18, "min": 1, "max": 50}),
                "whitelist_categories": ("BOOLEAN", {"default": True}),
                "scene_mode": (["random", "modern", "scifi", "fantasy", "nature", "urban_outdoor", "none"], {"default": "random"}),
                "composition_mode": (["random", "portrait", "scenery", "poster"], {"default": "random"}),
                "pose_mode": (["random", "standing", "sitting", "lying", "dynamic"], {"default": "random"}),
                "style_mode": (["custom", "random", "random_multi", "multi_tone", "multi_tone_warm", "multi_tone_cool", "anime_cel", "painterly", "watercolor", "retro90s", "minimal", "dark_drama", "ink_wash"], {"default": "random"}),
                "identity": ("STRING", {"multiline": True, "default": DEFAULT_IDENTITY}),
                "style": ("STRING", {"multiline": True, "default": DEFAULT_STYLE}),
            },
            "optional": {
                "negative": ("STRING", {"multiline": True, "default": DEFAULT_NEG}),
                "tone_mode": (["random", "muted", "warm", "cool", "natural"], {"default": "random"}),
                "building_boost": ("BOOLEAN", {"default": True}),
                "size_scale": ("FLOAT", {"default": 1.0, "min": 1.0, "max": 2.0, "step": 0.25}),
                "item_chance": ("FLOAT", {"default": 0.25, "min": 0.0, "max": 1.0, "step": 0.05}),
            },
        }

    RETURN_TYPES = ("STRING", "STRING", "STRING", "INT", "INT")
    RETURN_NAMES = ("positive", "negative", "picked_tags", "width", "height")
    FUNCTION = "run"
    CATEGORY = "anima"

    def run(self, seed, artists, min_tags, max_tags, whitelist_categories, scene_mode, composition_mode, pose_mode, style_mode,
            identity, style, negative="", tone_mode="random", building_boost=True,
            size_scale=1.0, item_chance=0.25):
        rng = random.Random(seed)
        lines = _load_lines()
        cats = _load_cats()

        # 最多尝试 30 行，直到凑够足够 tag
        picked = []
        for _ in range(30):
            row = rng.choice(lines)
            cand = []
            for p in [x.strip() for x in row.split(',')]:
                if not p or p.isdigit():
                    continue
                if p in BLACKLIST or _conflict(p):
                    continue
                if whitelist_categories:
                    cat = cats.get(p)
                    if cat is None or cat not in ALLOWED_CATS:
                        continue
                cand.append(p)
            if len(cand) >= max(3, min_tags):
                lo = max(1, min(min_tags, max_tags))
                hi = max(lo, max_tags)
                n = rng.randint(lo, min(hi, len(cand)))
                picked = rng.sample(cand, n)
                break
            if len(cand) > len(picked):
                picked = cand

        artist = rng.choice([a.strip() for a in artists.split('|') if a.strip()]) if artists else ''

        # 构图模式
        if composition_mode in COMPOSITION_MODES:
            comp = rng.choice(COMPOSITION_MODES[composition_mode])
        elif composition_mode == 'random':
            # scenery 会把角色压成远景小点，与角色卡诉求冲突，随机时不再抽
            comp = rng.choice(COMPOSITION_MODES[rng.choice(['portrait', 'poster'])])
        else:
            comp = rng.choice(SHOT_POOL)

        angle = rng.choice(ANGLE_POOL)
        gaze = rng.choice(GAZE_POOL)

        # 构图 / 镜头 / 距离（构图必带，镜头和距离大概率）
        composition_extra = ''
        if rng.random() < 0.95:
            composition_extra = rng.choice(COMPOSITION_POOL)
        lens = ''
        if rng.random() < 0.70:
            lens = rng.choice(LENS_POOL)
        distance = ''
        if rng.random() < 0.55:
            distance = rng.choice(DISTANCE_POOL)

        if composition_mode == 'scenery':
            width, height = rng.choice([(1344, 768), (1216, 832), (1536, 640), (1344, 832)])
        elif composition_mode == 'poster':
            width, height = rng.choice([(832, 1216), (768, 1344), (896, 1152), (1024, 1024)])
        else:
            width, height = rng.choice(SIZE_POOL)

        # 场景模式
        scene = ''
        if scene_mode == 'random':
            mode = rng.choice(['modern', 'scifi', 'fantasy', 'nature', 'urban_outdoor'])
            scene = rng.choice(SCENE_POOLS[mode])
        elif scene_mode in SCENE_POOLS:
            scene = rng.choice(SCENE_POOLS[scene_mode])

        # 额外环境词（从 CSV 的 596 条 physical_locations 里随机）
        env_extra = ''
        env_pool = _load_env_tags()
        if env_pool and rng.random() < 0.55:
            env_extra = rng.choice(env_pool)

        # 天气（独立随机，75% 概率）
        weather = ''
        if rng.random() < 0.75:
            weather = rng.choice(WEATHER_POOL)

        # 时间（独立随机，85% 概率）
        time_of_day = ''
        time_boost = ''
        if rng.random() < 0.85:
            time_of_day = rng.choice(TIME_POOL)
            # 夜间/白天强化
            if any(w in time_of_day for w in NIGHT_WORDS):
                time_boost = NIGHT_BOOST
            elif any(w in time_of_day for w in DAY_WORDS):
                _bright = ' '.join([scene or '', env_extra or '', weather or '', ' '.join(picked)]).replace('_', ' ').lower()
                if not any(h in _bright for h in BRIGHT_SCENE_HINTS):
                    time_boost = DAY_BOOST

        # 手持物品（独立随机，默认 25% 概率，可用 item_chance 调）
        item = ''
        if rng.random() < item_chance:
            item = rng.choice(ITEM_POOL)

        # 姿势：优先用抽到的，否则按 pose_mode 补一个
        POSE_WORDS = ('standing', 'sitting', 'kneeling', 'lying', 'crouching',
                      'squatting', 'seiza', 'wariza', 'indian style', 'jumping',
                      'running', 'walking', 'falling', 'dancing', 'sprawled',
                      'leaning', 'on back', 'on stomach', 'all fours', 'on one knee',
                      'crossed legs', 'hugging own legs', 'stretching')
        picked_pose = next((t.replace('_', ' ') for t in picked
                            if any(p in t.replace('_', ' ').lower() for p in POSE_WORDS)), None)
        if picked_pose:
            pose_tag = None  # 已有姿势，不重复加
        elif pose_mode in POSE_MODES:
            pose_tag = rng.choice(POSE_MODES[pose_mode])
        elif pose_mode == 'random':
            pose_tag = rng.choice(POSE_MODES[rng.choice(['standing', 'sitting', 'lying', 'dynamic'])])
        else:
            pose_tag = None

        parts = []
        if artist:
            parts.append(artist)
        parts.append(identity.strip())
        if picked:
            parts.append(', '.join(t.replace('_', ' ') for t in picked))
        if scene:
            parts.append(scene)
        if env_extra:
            parts.append(env_extra)
        if time_of_day:
            parts.append(time_of_day)
        if time_boost:
            parts.append(time_boost)
        if weather:
            parts.append(weather)
        if item:
            parts.append(item)
        if pose_tag:
            parts.append(pose_tag)
        parts.append(f'{comp}, {angle}, {gaze}')
        if composition_extra:
            parts.append(composition_extra)
        if lens:
            parts.append(lens)
        if distance:
            parts.append(distance)
        parts.append(QUALITY_WORDS)
        # 画风：custom 用传入的，其他从池里选
        if style_mode in STYLE_POOLS:
            style_text = STYLE_POOLS[style_mode]
        elif style_mode == 'random_multi':
            # 只在三个色调变体里随机
            style_text = STYLE_POOLS[rng.choice(MULTI_TONE_VARIANTS)]
        elif style_mode == 'random':
            # 只在"其他风格池"里随机（三个 multi_tone 是手动选的，不参与随机）
            style_text = STYLE_POOLS[rng.choice(OTHER_STYLES)]
        elif style_mode == 'none':
            style_text = ''
        else:
            style_text = style.strip()
        if style_text:
            parts.append(style_text)

        # 色调：独立于画风
        if tone_mode == 'random':
            tone_text = TONE_POOLS[rng.choice(TONE_VARIANTS)]
        else:
            tone_text = TONE_POOLS.get(tone_mode, '')
        if tone_text:
            parts.append(tone_text)

        positive = ', '.join([p for p in parts if p])

        # 只有抽到城市 / 高楼类场景时才追加建筑优化词
        if building_boost:
            _hay = ' '.join([scene or '', env_extra or '', ' '.join(picked)])
            _hay = _hay.replace('_', ' ').lower()
            if any(re.search(r'(?<![a-z])' + re.escape(h) + r'(?![a-z])', _hay)
                   for h in BUILDING_HINTS):
                positive = positive + ', ' + BUILDING_BOOST

        # 夜间时给负面追加排亮词（白天不影响）
        neg_out = negative or DEFAULT_NEG
        if time_boost == NIGHT_BOOST:
            neg_out = neg_out + ', ' + NIGHT_NEG

        # 分辨率倍率：直接生成 2K，不走超分。
        # 放大后统一按长边上限收口 —— SD1.5 在大画布上边缘注意力会退化，
        # 长边超过约 2048 时两侧容易出现黑边。
        if size_scale and size_scale > 1.0:
            w = float(width) * size_scale
            h = float(height) * size_scale
            longest = max(w, h)
            if longest > MAX_SIDE:
                k = MAX_SIDE / longest
                w *= k
                h *= k
            width = int(round(w / 8.0) * 8)
            height = int(round(h / 8.0) * 8)
        return (positive, neg_out, ', '.join(picked), width, height)


NODE_CLASS_MAPPINGS = {"AnimaChouka": AnimaChouka}
NODE_DISPLAY_NAME_MAPPINGS = {"AnimaChouka": "Anima 抽卡（角色固定）"}

WEB_DIRECTORY = "./web"
__all__ = ["NODE_CLASS_MAPPINGS", "NODE_DISPLAY_NAME_MAPPINGS", "WEB_DIRECTORY"]
