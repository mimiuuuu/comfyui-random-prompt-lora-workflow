# -*- coding: utf-8 -*-
"""Anima 抽卡节点（白名单优化版）：场景感知 + 角色防覆盖 + 零冲突光影与构图联动。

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


DEFAULT_IDENTITY = (
    "your_trigger_word, 1girl, solo, long silver hair, blue eyes, hair ribbon"
)

DEFAULT_STYLE = (
    "rim light on hair edges, clear form shadows on skin and fabric, ambient bounce light, "
    "preserve original material colors, natural object colors kept in shadow, "
    "locally varied colors not globally tinted, "
    "multi-tone shading, thin brown outlines, "
    "crisp sharp shadow edge on skin, gentle blurred shadow edges on fabric, "
    "soft gradient transition between colors, clean structure lines on clothing folds, "
    "detailed environmental background, scene fills the frame, cinematic composition"
)

DEFAULT_NEG = (
    "worst quality, low quality, bad anatomy, deformed, bad hands, extra limbs, watermark, text, "
    "title, subtitle, caption, lettering, english text, chinese text, logo, signature, "
    "speech bubble, comic panel text, credits, typography, word, writing, "
    "furry, anthro, animal face, muzzle, snout, fur, beast, "
    "flying car, flying cars, hovering vehicle, "
    "pointy ears, elf ears, elf, pointed ears, "
    "3D, realistic, render, shiny skin, glossy skin, bloom, heavy gradient, "
    "saturated, vivid, oversaturated, neon colors, posterized, color banding, "
    "dense hatching, busy fabric detail, cluttered clothing lines, lines on skin, "
    "hard-edged shadow on clothes, simple background, white background, blank background, "
    "empty background, border, frame, picture frame, flat backdrop"
)

DEFAULT_ARTISTS = ""

# 精简质量词（契合 Anima / Qwen3 编码器，去除 Pony 系 score_9/score_8 与重复词）
QUALITY_WORDS = (
    "masterpiece, best quality, very aesthetic, extremely detailed, "
    "absurdres, highres, newest, year 2025"
)

# 收紧后的 14 个干净 Danbooru 类别
# 已移除高污染或已被专用池接管的 9 个类别：
#   special_backgrounds, color_scheme, thematic_settings, physical_locations,
#   camera_angle_perspective, camera_focus_subject, camera_framing_composition,
#   gaze_direction_and_eye_contact, generic_clothing_interactions
ALLOWED_CATS = {
    'clothes_and_accessories',
    'background_objects',
    'standard_physical_descriptors',
    'actions',
    'poses',
    'one_handed_character_items',
    'two_handed_character_items',
    'expressions_and_mental_state',
    'specific_garment_interactions',
    'female_physical_descriptors',
    'holding_small_items',
    'holding_large_items',
    'lighting_and_vfx',
    'abstract_symbols',
}

# 穿搭核心类别 & 表情动作类别（用于配额抽样，保证穿搭成套性）
CLOTHES_CATS = {'clothes_and_accessories', 'specific_garment_interactions'}
EXPR_POSE_CATS = {'expressions_and_mental_state', 'actions', 'poses'}

# 父子标签去重时的泛词集合（仅在同批存在 *_<word> 时移除裸词 <word>）
GENERIC_PARENT_TAGS = {
    'gloves', 'dress', 'jacket', 'hairband', 'skirt', 'shirt', 'hat', 'coat',
    'shoes', 'boots', 'socks', 'ribbon', 'bow', 'sleeves', 'pantyhose',
    'thighhighs', 'choker', 'necklace', 'earrings', 'bag', 'flower', 'sword',
    'umbrella', 'cup', 'book', 'phone', 'glasses', 'vest', 'sweater', 'hoodie',
    'shorts', 'pants', 'cape', 'scarf', 'belt', 'apron', 'collar', 'tie',
    'uniform', 'headdress', 'hairpin', 'bracelet', 'ring', 'watch', 'weapon',
    'cardigan', 'blouse', 'sandals', 'sneakers', 'heels', 'capelet',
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
OTHER_STYLES = ['anime_cel', 'painterly', 'watercolor', 'retro90s', 'minimal', 'dark_drama', 'ink_wash']

# 色调池（独立于画风）：只描述整体调色板，不带光照/时间词。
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

# 近景/半身景别兼容的姿势子集
CLOSE_COMPAT_POSES = [
    'standing', 'sitting', 'sitting on chair', 'sitting on windowsill',
    'leaning against wall', 'leaning forward', 'standing with hands behind back',
]
CLOSE_FRAMINGS = {'close-up', 'portrait', 'face focus', 'upper body'}

# 建筑反光优化（仅室外城市/高楼场景触发，且按昼夜分开）
BUILDING_HINTS = (
    'city', 'cityscape', 'urban', 'downtown', 'metropolis', 'skyline',
    'skyscraper', 'highrise', 'high-rise', 'high rise', 'building', 'tower',
    'architecture', 'rooftop', 'balcony', 'street',
    'bridge', 'overpass', 'highway', 'plaza', 'crosswalk',
)

MAX_SIDE = 2048   # 2K 直出的长边上限

BUILDING_BOOST_DAY = (
    'curtain wall glass facade, large glass panels, ribbon windows, '
    'horizontal window bands, office tower, modern highrise, '
    'glass windows with strong reflections, sky and clouds reflected in windows, '
    'bright sun highlights on glass, varied window brightness, glossy specular glass'
)

BUILDING_BOOST_NIGHT = (
    'curtain wall glass facade, glowing lit office windows, '
    'city lights reflected in glass, varied warm and cool window brightness, '
    'modern highrise architecture'
)

# 兼容旧引用别名
BUILDING_BOOST = BUILDING_BOOST_DAY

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
        # 从 urban_outdoor 迁入的室内场景
        "saloon interior with wooden bar", "aquarium tunnel with fish",
        "botanical garden greenhouse", "laundromat with washing machines",
        "retro arcade with glowing machines", "sushi restaurant counter",
        "ice cream parlor", "patisserie with cake display",
        "matcha tea house",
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
        "shrine path lined with torii gates",
        "rooftop pool overlooking the city",
        "bakery storefront with bread display window",
        "flower shop storefront with bouquets outside", "convenience store at night",
        "ramen shop with noren curtain", "izakaya with red lanterns",
        "kissaten retro coffee shop",
        "street food stall with steam",
        "fish market stall with ice", "fruit stand with colorful produce",
        "pharmacy storefront",
        "stationery shop with notebooks", "toy store window display",
        "barbershop with striped pole", "tailor shop with fabric rolls",
        "dusty western town with wooden buildings",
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

# 天气池（已移除与负面词 hazy 直接冲突的 "hazy"）
WEATHER_POOL = [
    "clear sky", "sunny day", "partly cloudy", "overcast sky", "cloudy sky",
    "light rain", "rainy day", "heavy rain", "thunderstorm", "drizzle",
    "snowy day", "light snow", "snowfall", "foggy", "misty morning",
    "windy", "stormy", "after rain", "wet ground reflections",
]

# 时间池（独立随机）
TIME_POOL = [
    "morning", "early morning", "noon", "afternoon", "late afternoon",
    "golden hour", "sunset", "dusk", "twilight", "blue hour",
    "evening", "night", "late night", "midnight", "dawn", "daytime",
]

# 夜间时间词（压暗并追加排亮负面词）
NIGHT_WORDS = ('night', 'midnight', 'evening')
TWILIGHT_WORDS = ('dusk', 'twilight', 'blue hour')
GOLDEN_WORDS = ('golden hour', 'sunset', 'dawn', 'late afternoon')

# 夜间时追加到负面的排亮词
NIGHT_NEG = (
    "bright day, daylight, sunlight, sunlit, overexposed, washed out, "
    "high key lighting, bright background"
)

# 兼容旧别名（不含 even illumination）
NIGHT_BOOST = (
    "dark night, night sky, moonlight, low key lighting, dim ambient light, "
    "dark shadows, deep darkness, night atmosphere"
)
DAY_WORDS = ('morning', 'noon', 'afternoon', 'daytime', 'golden hour', 'sunset', 'dawn')
DAY_BOOST = "daylight, directional sunlight, clear form shadows"

# 动态光影模板池（替代写死的 upper left 和冲突的 even illumination）
INDOOR_NIGHT_LIGHTS = [
    "warm interior lamp lighting, soft directional shadows, cozy low-key contrast, subtle window night reflection",
    "overhead soft room glow, gentle form shadows on skin and fabric, deep corner shadows, calm indoor night lighting",
    "warm desk lamp key light, rich chiaroscuro contrast, cool faint night light from window, cozy ambient bounce",
]
INDOOR_DAY_LIGHTS = [
    "natural daylight streaming through windows, crisp diagonal side lighting, cool ambient bounce light, clear form shadows",
    "bright window side-lighting, soft rim light along hair edges, delicate indoor bounce light, clean shadow edges",
    "warm diagonal sunbeams entering room, distinct light and shadow shapes on floor, crisp fabric fold shading",
]
OUTDOOR_NIGHT_LIGHTS = [
    "crisp silver moonlight, deep night shadows, subtle rim light on hair, cool dark ambient atmosphere",
    "warm streetlamp key light contrasting cool night shadows, glowing ambient reflections, low-key night atmosphere",
    "soft moonlight paired with distant glowing city lights, clear shadow silhouettes, rich night color depth",
]
OUTDOOR_DAY_LIGHTS = [
    "strong directional sunlight from the upper left, crisp cast shadows, bright rim light on hair edges, clear sky bounce light",
    "bright diagonal side sunlight, sharp shadow edge on skin, gentle luminous bounce fill, clean daylight contrast",
    "crisp backlit sunlight creating glowing hair rim light, cool sky fill light on shaded planes, lively natural contrast",
]

# 已经足够亮的场景/天气：避免强过曝
BRIGHT_SCENE_HINTS = (
    'snow', 'ice', 'icy', 'glacier', 'frozen', 'desert', 'dune', 'beach', 'sand',
    'cloud', 'moon surface', 'salt flat', 'salt lake', 'wheat field', 'flower field',
    'sunflower', 'lavender',
)

# 场景分类关键词
_SPACE_HINTS = (
    'space station', 'outer space', 'spaceship', 'deep space', 'nebula', 'galaxy',
    'moon surface', 'moon base', 'mars colony', 'asteroid', 'zero gravity',
    'orbital', 'dyson sphere', 'satellite orbit', 'cosmic void', 'binary stars',
    'space elevator', 'generation ship', 'alien planet', 'meteor impact',
    'cryo sleep', 'lunar barren',
)
_UNDERWATER_HINTS = (
    'underwater', 'coral reef', 'ocean floor', 'kelp forest', 'sunken ruins',
    'sunken temple', 'shipwreck on the ocean',
)
_OUTDOOR_OVERRIDE_HINTS = (
    'rooftop', 'balcony', 'outdoor', 'street', 'alley', 'square', 'plaza',
    'park ', 'park,', 'pier', 'bridge', 'platform', 'playground', 'storefront',
    'market', 'stall', 'front yard', 'porch', 'courtyard', 'harbor', 'marina',
    'canal', 'promenade', 'road', 'path', 'trail', 'field', 'beach', 'seashore',
    'cliff', 'lake', 'river', 'mountain', 'forest', 'meadow', 'canyon', 'desert',
    'prairie', 'grassland', 'badlands', 'wasteland', 'marsh', 'swamp', 'tundra',
    'waterfall', 'gorge', 'volcano ', 'volcanic ', 'glacier', 'skyline',
    'cityscape', 'viewpoint', 'overpass', 'highway', 'crosswalk', 'entrance',
    'boardwalk', 'island', 'coast', 'valley', 'hill', 'grove', 'geyser',
    'great wall', 'wind-swept', 'fishing boat', 'sailboat', 'ferry boat',
    'small boat', 'rowboat', 'camp', 'cattle ranch', 'wooden fences',
    'town', 'village', 'stadium seating', 'amusement park', 'vending machines',
    'parked bicycles', 'shop fronts', 'shops across', 'fence running',
    'shop windows lined', 'garden with', 'bonsai',
)
_INDOOR_HINTS = (
    'interior', 'room', 'classroom', 'hallway', 'corridor', 'subway', 'train ',
    'cafe', 'library', 'museum', 'hospital', 'office', 'kitchen', 'bathroom',
    'attic', 'basement', 'studio', 'theater', 'mall', 'lobby', 'cabin',
    'cockpit', 'chamber', 'tavern', 'cave', 'cavern', 'tomb', 'temple hall',
    'temple interior', 'palace interior', 'dome interior', 'laundromat',
    'arcade', 'karaoke', 'gymnasium', 'swimming pool', 'gym ', 'cubicle',
    'lab', 'laboratory', 'workshop', 'greenhouse', 'aquarium', 'closet',
    'lecture hall', 'lounge', 'chapel', 'church', 'courtroom', 'public bath',
    'sauna', 'club', 'factory floor', 'atrium', 'server room', 'castle hall',
    'witch hut', 'parlor', 'patisserie', 'tea house', 'bakery with bread',
    'ramen shop', 'sushi restaurant', 'bookstore', 'department store',
    'convenience store aisle', 'planetarium', 'reading room', 'tennis court',
    'booth', 'police station', 'underwater research facility',
    'underground megacity', 'underground civilization', 'arcology',
    'abandoned cyberpunk factory', 'subway station', 'train station',
    'airport terminal', 'bus interior', 'taxi interior', 'saloon',
    'bar ', 'bar,', 'shop counter', 'restaurant counter', 'aisle',
)
_FIXED_NIGHT_HINTS = (
    'at night', 'night sky', 'starry', 'milky way', 'meteor shower', 'aurora',
    'full moon', 'fireflies', 'fireworks', 'lantern festival', 'campfire under',
    'star trails', 'neon city at night', 'eclipse', 'shooting stars',
    'cyberpunk',
)
_NEON_HINTS = (
    'neon', 'cyberpunk', 'hologram', 'holographic', 'karaoke', 'retro arcade',
)
_SNOW_HINTS = (
    'snow', 'snowy', 'snowstorm', 'frozen', 'glacier', 'ice palace',
    'tundra', 'winter', 'aurora',
)
_ARID_HINTS = (
    'desert', 'dune', 'dry cracked', 'badlands', 'dry riverbed', 'canyon',
    'mesa', 'western town', 'mining town', 'arid', 'wasteland', 'sand',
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
    # 无身体连接的肢体
    'disembodied_hand', 'disembodied_hands', 'disembodied_head',
    'floating_hand', 'floating_hands', 'detached_hand', 'detached_hands',
    'disembodied_arm', 'extra_hand', 'hand_out_of_frame',
    # 冲突/多余主体/异族
    'kiss', 'kissing', 'muscular', 'afterimage',
    'pointy_ears', 'elf_ears', 'pointed_ears', 'elf', 'elven', 'half-elf',
    'long_pointy_ears', 'ear_elf', 'animal_ears', 'fake_animal_ears', 'fake_ears',
    'tail', 'multiple_tails', 'fluffy_tail', 'fake_tail',
    'circle', 'original', 'no_humans', 'male_focus', 'old_man', 'elderly', 'child',
    'male', 'female', '1girl', 'solo', 'looking_at_viewer',
    # 景别/视角/视线（由 SHOT_POOL / ANGLE_POOL / GAZE_POOL 统一控制）
    'full_body', 'upper_body', 'cowboy_shot', 'close-up', 'closeup', 'portrait',
    'wide_shot', 'medium_shot', 'full-body',
    'from_side', 'from_behind', 'from_above', 'from_below', 'from_outside',
    'three-quarter_view', 'profile', 'dutch_angle', 'over_the_shoulder',
    'looking_back', 'looking_away', 'looking_to_the_side', 'looking_up', 'looking_down',
    'looking_at_another', 'facing_viewer', 'facing_away', 'eye_contact',
}

# 镜头/视角池
ANGLE_POOL = [
    "from side", "from behind", "from above", "from below",
    "three-quarter view", "profile", "dutch angle", "over the shoulder",
    "from outside", "high angle", "low angle",
]

# 景别池（平衡日常构图，不再隐式混入 poster）
SHOT_POOL = [
    "full body", "cowboy shot", "upper body", "close-up",
    "wide shot", "medium shot", "portrait",
]
RANDOM_FRAMING_POOL = [
    "cowboy shot", "medium shot", "upper body", "full body",
    "portrait", "wide environmental shot", "cowboy shot", "medium shot",
]

# 视线池（含不看向镜头）
GAZE_POOL = [
    "looking at viewer", "looking away", "looking to the side",
    "looking back", "closed eyes", "looking up", "looking down",
    "eye contact",
]
BEHIND_GAZE_POOL = ["looking back", "looking away", "looking to the side"]

# 构图池（已移除易毁几何/透视的 dutch angle composition、flat lay composition）
COMPOSITION_POOL = [
    "rule of thirds", "centered composition", "symmetric composition",
    "diagonal composition", "leading lines", "framed composition",
    "negative space", "golden ratio composition", "low horizon line",
    "high horizon line", "foreground elements", "depth layers",
    "triangle composition", "s-curve composition", "radial composition",
    "layered composition", "off-center subject",
    "tight framing", "loose framing", "silhouette composition",
    "backlit composition", "reflection composition", "framed by arches",
    "shot from a doorway", "through-window composition", "corner composition",
    "balance composition", "asymmetrical composition", "vanishing point",
    # 正面 / 平视 / 街拍
    "straight-on view", "frontal view", "flat frontal composition",
    "seen from across the street", "parallel to the facade",
    "side-on view", "eye-level street view", "head-on shot",
    "linear composition", "horizontal composition",
    "film photography composition", "documentary style framing",
    "symmetrical facade view", "candid street photography",
]

# 干净光学镜头池（已移除 fisheye / tilt-shift / chromatic aberration / vignetting / lens flare，并避免 85mm portrait 误导全身景别）
LENS_POOL = [
    "35mm lens", "50mm lens", "85mm lens",
    "shallow depth of field", "deep focus", "soft bokeh",
    "natural depth of field",
]

# 保留常量向后兼容（不再随机注入正面，避免与景别冲突）
DISTANCE_POOL = [
    "close distance", "medium distance", "distant shot",
    "far shot", "intimate framing",
]

# 构图模式池（poster 已移除与负面 border/frame 直接冲突的 subtle border frame）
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
        'art print layout, bold composition, minimal elements',
    ],
}

# 预编译冲突过滤正则（词边界精确匹配，减少对无害背景物的误伤）
_NON_CAT_ANATOMY_RE = re.compile(
    r'(?:^|_)(?:'
    r'horns?|antlers?|wings?|halo|fins?|gills?|scales?|mermaid|centaur|slime|'
    r'zombie|skeleton|cyborg|android|mecha|robot|demon|angel|fairy|vampire|'
    r'ghost|monster|alien|tentacles?|fangs?|'
    r'extra_eyes?|third_eye|sclera|empty_eyes?|blank_eyes?|symbol-shaped_pupils|'
    r'slit_pupils|mismatched_sclera|glowing_eye|'
    r'mole|freckles|scars?|tattoo|blood|wound|injury|bandage|bandaid|bruise'
    r')(?:$|_)'
)
_HAIRSTYLE_RE = re.compile(
    r'(?:^|_)(?:'
    r'twintails?|twin_braids?|ponytails?|braids?|braided_bun|hair_bun|'
    r'double_bun|single_bun|bob_cut|hime_cut|drill_hair|ringlets|ahoge|'
    r'hair_over_eye|hair_over_one_eye|covered_eyes|short_hair|very_short_hair|'
    r'buzz_cut|pixie_cut|bowl_cut|crew_cut|afro|dreadlocks?|bald|'
    r'asymmetrical_hair|messy_hair|spiky_hair|curly_hair|wavy_hair|'
    r'sidelocks|side_locks|blunt_bangs|straight_hair|flipped_hair|'
    r'hair_flip|hair_intakes?|hair_flaps|hair_behind_ear|bun_cover'
    r')(?:$|_)'
)
_EYE_OCCLUDER_RE = re.compile(
    r'(?:^|_)(?:blindfold|eyepatch|sunglasses|opaque_glasses|goggles_over_eyes|shaded_face)(?:$|_)'
)
_ECCHI_SENSITIVE_RE = re.compile(
    r'(?:upskirt|panties|panty|bra_|_bra$|^bra$|bikini|swimsuit|lingerie|'
    r'underwear|cleavage|cameltoe|naked|nude|nipple|see-through|undressing|'
    r'clothes_lift|skirt_lift|shirt_lift|dress_lift|sweater_lift|'
    r'_aside$|_pull$|_slip$|^untied_|_untied_|torn_clothes|torn_pantyhose|'
    r'torn_bodysuit|wardrobe_malfunction|playboy_bunny|bunnysuit|'
    r'bodystocking|leotard_pull|bondage|bdsm|restraints|handcuffs|'
    r'rape|gore|corruption|pregnant|pregnancy|obese|gigantic_breasts|'
    r'huge_breasts|muscular|(?:^|_)abs(?:$|_)|wet_clothes|strap_slip)'
)
_META_LEAK_RE = re.compile(
    r'(?:^|_)(?:'
    r'looking_at_another|crowd|audience|background_characters|holding_hands|'
    r'hug|hugging|kiss|kissing|carrying|piggyback|couple|talking|fighting|'
    r'virtual_youtuber|crossover|pokemon|blurry|motion_lines|outline|'
    r'chromatic_aberration|vignetting|lens_flare|backlighting|dappled_sunlight|'
    r'sunlight|moonlight|sunbeam|shadow|silhouette|monochrome|greyscale|sepia|'
    r'white_border|border|frame|speech_bubble|text|outdoors|indoors|'
    r'night|day|sunset|sunrise|rain|rainy|snow|snowing|snowflakes|fog|'
    r'sky|blue_sky|cloudy_sky|night_sky|starry_sky|dark_room|dark_clouds|'
    r'cafe|bedroom|classroom|beach|ocean|forest|city'
    r')(?:$|_)'
)
_SKIN_CONFLICT_TAGS = {
    'colored_skin', 'dark_skin', 'pale_skin', 'tan', 'tanned_skin', 'sunburn',
    'dark-skinned', 'blue_skin', 'green_skin', 'grey_skin', 'red_skin',
    'purple_skin', 'orange_skin', 'pink_skin',
}

_lines_cache = None
_cat_cache = None
_env_cache = None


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


def _load_env_tags():
    """保留函数供外部兼容调用（主流程已停用随机拼 env_extra）。"""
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
    """过滤与固定猫娘角色、构图、画风或安全规范冲突的 Danbooru tag。"""
    if re.search(r'_hair$', t) or re.search(r'_eyes$', t):
        return True
    if re.search(r'\([^)]*\)$', t):
        return True
    if t.endswith('_background') or t in ('background', 'simple_background', 'no_background'):
        return True
    if t.endswith('_theme'):
        return True
    if t in _SKIN_CONFLICT_TAGS:
        return True
    # 拦截除 cat_ears / animal_ear_fluff 外的耳朵 tag
    if re.search(r'(?:^|_)ears$', t) and t not in ('cat_ears',):
        return True
    # 拦截除 cat_tail 外的尾巴 tag
    if re.search(r'(?:^|_)tails?$', t) and t != 'cat_tail':
        return True
    # 拦截非猫耳猫尾的异族器官、发型覆盖、遮眼物、擦边与元标签泄漏
    if _NON_CAT_ANATOMY_RE.search(t):
        return True
    if _HAIRSTYLE_RE.search(t):
        return True
    if _EYE_OCCLUDER_RE.search(t):
        return True
    if _ECCHI_SENSITIVE_RE.search(t):
        return True
    if _META_LEAK_RE.search(t):
        return True
    return False


def _dedup_tags(tags):
    """移除同批重复词，以及已被更具体 *_<word> 覆盖的裸泛词。"""
    seen = set()
    uniq = []
    for t in tags:
        if t not in seen:
            seen.add(t)
            uniq.append(t)

    result = []
    for t in uniq:
        if t in GENERIC_PARENT_TAGS:
            suffix = '_' + t
            if any(other != t and other.endswith(suffix) for other in uniq):
                continue
        result.append(t)
    return result


def _pick_balanced_tags(cand, cats, n, rng):
    """按配额优先保留同图成套穿搭，再补充表情/动作与小道具。"""
    if len(cand) <= n:
        return list(cand)

    clothes = [t for t in cand if cats.get(t) in CLOTHES_CATS]
    expr_pose = [t for t in cand if cats.get(t) in EXPR_POSE_CATS]
    props_other = [t for t in cand if t not in clothes and t not in expr_pose]

    rng.shuffle(clothes)
    rng.shuffle(expr_pose)
    rng.shuffle(props_other)

    # 穿搭核心约占 60%
    clothes_quota = min(len(clothes), max(1, int(round(n * 0.6)))) if clothes else 0
    picked = clothes[:clothes_quota]
    rem_clothes = clothes[clothes_quota:]

    # 表情/动作 1~2 个
    expr_quota = min(len(expr_pose), 2 if n >= 5 else 1) if expr_pose else 0
    picked.extend(expr_pose[:expr_quota])
    rem_expr = expr_pose[expr_quota:]

    # 剩余名额先补道具，再回填同套穿搭与表情
    remaining = n - len(picked)
    if remaining > 0:
        take = props_other[:remaining]
        picked.extend(take)
        remaining -= len(take)
    if remaining > 0:
        take = rem_clothes[:remaining]
        picked.extend(take)
        remaining -= len(take)
    if remaining > 0:
        take = rem_expr[:remaining]
        picked.extend(take)

    return picked[:n]


def _classify_scene(scene_text):
    """根据场景文本分类物理空间属性，避免室内下雪、太空下雨、深夜太阳反光。"""
    s = (scene_text or '').lower()

    is_space = any(k in s for k in _SPACE_HINTS)
    is_underwater = any(k in s for k in _UNDERWATER_HINTS)
    is_neon = any(k in s for k in _NEON_HINTS)
    is_snow_scene = any(k in s for k in _SNOW_HINTS)
    is_arid_scene = any(k in s for k in _ARID_HINTS)
    is_bright_scene = any(k in s for k in BRIGHT_SCENE_HINTS)

    # 判定室内/室外（带显式室外覆盖，防止街景/天台/店面外观被误判室内）
    has_outdoor_override = any(k in s for k in _OUTDOOR_OVERRIDE_HINTS)
    # 明确写了 interior / room / underground 等强室内词仍判为室内（除 rooftop/balcony 外）
    strong_indoor = any(
        k in s for k in (
            'interior', 'classroom', 'hallway', 'corridor', 'subway train',
            'train interior', 'bus interior', 'taxi interior', 'greenhouse',
            'aquarium tunnel', 'planetarium', 'reading room', 'lobby',
            'attic', 'basement', 'office room', 'cozy bedroom', 'kitchen',
            'bathroom', 'laundromat', 'arcade', 'karaoke', 'saloon interior',
            'temple hall', 'castle hall', 'underwater research facility',
        )
    )
    if is_space or is_underwater:
        is_indoor = False
    elif strong_indoor and not any(k in s for k in ('rooftop', 'balcony', 'street')):
        is_indoor = True
    elif has_outdoor_override:
        is_indoor = False
    else:
        is_indoor = any(k in s for k in _INDOOR_HINTS)

    is_fixed_night = any(k in s for k in _FIXED_NIGHT_HINTS)
    is_fixed_time = any(
        k in s for k in (
            'at sunset', 'golden hour', 'at dusk', 'at dawn', 'at noon',
            'at high noon', 'red sky',
        )
    )

    return {
        'is_space': is_space,
        'is_underwater': is_underwater,
        'is_indoor': is_indoor,
        'is_fixed_night': is_fixed_night,
        'is_fixed_time': is_fixed_time,
        'is_neon': is_neon,
        'is_snow_scene': is_snow_scene,
        'is_arid_scene': is_arid_scene,
        'is_bright_scene': is_bright_scene,
    }


def _select_lighting(meta, time_kind, rng):
    """按场景与昼夜动态生成无冲突光影词（不含 even illumination）。"""
    if meta['is_space']:
        return "cosmic starlight, glowing nebula rim light, crisp high-contrast space lighting"
    if meta['is_underwater']:
        return "underwater caustics, shimmering light rays from above, cool aquatic bounce light"
    if meta['is_neon'] and (time_kind == 'night' or meta['is_fixed_night'] or meta['is_indoor']):
        return "vibrant neon rim lighting, colorful glowing reflections, deep shadows, rich lighting contrast"
    if meta['is_indoor']:
        if time_kind == 'night':
            return rng.choice(INDOOR_NIGHT_LIGHTS)
        return rng.choice(INDOOR_DAY_LIGHTS)
    # 室外
    if time_kind == 'night':
        return rng.choice(OUTDOOR_NIGHT_LIGHTS)
    if time_kind == 'twilight':
        return "twilight sky glow, cool blue-violet ambient light, warm glowing lights in the distance, subtle rim light"
    if time_kind == 'golden':
        return "warm golden directional sunlight, luminous amber rim light on hair, long soft shadows, rich atmospheric depth"
    if meta['is_bright_scene']:
        return "crisp natural sunlight, clear form shadows, balanced exposure, clean sky reflection"
    return rng.choice(OUTDOOR_DAY_LIGHTS)


def _infer_time_kind(time_str):
    if not time_str:
        return ''
    t = time_str.lower()
    if any(w in t for w in NIGHT_WORDS):
        return 'night'
    if any(w in t for w in TWILIGHT_WORDS):
        return 'twilight'
    if any(w in t for w in GOLDEN_WORDS):
        return 'golden'
    return 'day'


class AnimaChouka:
    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "seed": ("INT", {"default": 0, "min": 0, "max": 0xFFFFFFFFFFFFFFFF}),
                "artists": ("STRING", {"default": DEFAULT_ARTISTS}),
                "min_tags": ("INT", {"default": 6, "min": 1, "max": 50}),
                "max_tags": ("INT", {"default": 10, "min": 1, "max": 50}),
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

        lo = max(1, min(min_tags, max_tags))
        hi = max(lo, max_tags)
        need = max(2, lo)

        # 最多尝试 40 行，去重后再按穿搭优先配额挑选
        picked = []
        best_cand = []
        for _ in range(40):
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
            cand = _dedup_tags(cand)
            if len(cand) >= need:
                n = rng.randint(lo, min(hi, len(cand)))
                picked = _pick_balanced_tags(cand, cats, n, rng)
                break
            if len(cand) > len(best_cand):
                best_cand = cand
        if not picked and best_cand:
            n = min(hi, len(best_cand))
            picked = _pick_balanced_tags(best_cand, cats, n, rng)

        artist = rng.choice([a.strip() for a in artists.split('|') if a.strip()]) if artists else ''

        # 1. 构图 / 景别（random 改用日常构图池，不再隐式掺入 poster）
        if composition_mode in COMPOSITION_MODES:
            comp = rng.choice(COMPOSITION_MODES[composition_mode])
        elif composition_mode == 'random':
            comp = rng.choice(RANDOM_FRAMING_POOL)
        else:
            comp = rng.choice(SHOT_POOL)

        # 2. 机位角度（face focus 避免从背后拍）
        angle_choices = [a for a in ANGLE_POOL if not (comp == 'face focus' and a == 'from behind')]
        angle = rng.choice(angle_choices)

        # 3. 视线（与 closed_eyes / from behind 互斥）
        if 'closed_eyes' in picked:
            gaze = ''
        elif angle == 'from behind':
            gaze = rng.choice(BEHIND_GAZE_POOL)
        else:
            gaze = rng.choice(GAZE_POOL)

        # 4. 构图词（过滤与当前角度矛盾的构图词）
        comp_choices = list(COMPOSITION_POOL)
        if angle in ('from side', 'profile', 'from behind', 'dutch angle', 'over the shoulder'):
            blocked = ('straight-on', 'frontal', 'head-on', 'symmetric', 'parallel to the facade')
            comp_choices = [c for c in comp_choices if not any(b in c for b in blocked)]
        if angle in ('from above', 'high angle', 'from below', 'low angle'):
            blocked = ('eye-level', 'straight-on', 'flat frontal')
            comp_choices = [c for c in comp_choices if not any(b in c for b in blocked)]
        composition_extra = ''
        if comp_choices and rng.random() < 0.85:
            composition_extra = rng.choice(comp_choices)

        # 5. 干净镜头光学词（50% 概率，已停用易冲突的 DISTANCE_POOL）
        lens = rng.choice(LENS_POOL) if rng.random() < 0.50 else ''

        # 画布比例
        if composition_mode == 'scenery':
            width, height = rng.choice([(1344, 768), (1216, 832), (1536, 640), (1344, 832)])
        elif composition_mode == 'poster':
            width, height = rng.choice([(832, 1216), (768, 1344), (896, 1152), (1024, 1024)])
        else:
            width, height = rng.choice(SIZE_POOL)

        # 6. 场景选择（已停用会污染场景和昼夜的 env_extra 随机拼接）
        scene = ''
        if scene_mode == 'random':
            mode = rng.choice(['modern', 'scifi', 'fantasy', 'nature', 'urban_outdoor'])
            scene = rng.choice(SCENE_POOLS[mode])
        elif scene_mode in SCENE_POOLS:
            scene = rng.choice(SCENE_POOLS[scene_mode])

        meta = _classify_scene(scene)
        s_low = scene.lower()

        # 7. 场景感知时间
        time_of_day = ''
        time_kind = ''
        if meta['is_space'] or meta['is_underwater']:
            time_of_day = ''
            time_kind = ''
        elif meta['is_fixed_night']:
            time_kind = 'night'
            if not any(w in s_low for w in ('night', 'midnight', 'starry', 'moon')):
                time_of_day = rng.choice(['night', 'late night', 'midnight'])
        elif meta['is_fixed_time']:
            if any(w in s_low for w in ('at sunset', 'golden hour', 'at dawn', 'red sky')):
                time_kind = 'golden'
            elif 'at dusk' in s_low:
                time_kind = 'twilight'
            else:
                time_kind = 'day'
        elif rng.random() < 0.85:
            time_of_day = rng.choice(TIME_POOL)
            time_kind = _infer_time_kind(time_of_day)

        # 8. 场景感知天气（室内、太空、水下绝不添加室外天气）
        weather = ''
        if scene and not (meta['is_space'] or meta['is_underwater'] or meta['is_indoor']):
            if rng.random() < 0.65:
                if meta['is_snow_scene']:
                    w_pool = [
                        'clear sky', 'partly cloudy', 'overcast sky',
                        'light snow', 'snowfall', 'snowy day', 'windy', 'foggy',
                    ]
                elif any(k in s_low for k in ('starry', 'milky way', 'meteor shower', 'star trails', 'clear sky')):
                    w_pool = ['clear sky', 'partly cloudy', 'windy']
                else:
                    w_pool = list(WEATHER_POOL)
                    if time_kind in ('night', 'twilight'):
                        w_pool = [w for w in w_pool if w not in ('sunny day', 'misty morning')]
                    if time_of_day not in ('', 'morning', 'early morning', 'dawn'):
                        w_pool = [w for w in w_pool if w != 'misty morning']
                    if meta['is_arid_scene']:
                        drop = {
                            'snowy day', 'light snow', 'snowfall', 'heavy rain',
                            'rainy day', 'wet ground reflections', 'drizzle',
                        }
                        w_pool = [w for w in w_pool if w not in drop]
                if w_pool:
                    weather = rng.choice(w_pool)

        # 9. 动态光影（彻底告别 even illumination 冲突）
        lighting_boost = _select_lighting(meta, time_kind, rng) if scene else ''

        # 10. 手持物品（picked 已含 holding 动作时跳过）
        item = ''
        has_holding = any('holding' in t.replace('_', ' ').lower() for t in picked)
        if not has_holding and rng.random() < item_chance:
            item = rng.choice(ITEM_POOL)

        # 11. 姿势（优先保留 picked 中的姿势；近景/半身景别只补兼容姿势）
        POSE_WORDS = (
            'standing', 'sitting', 'kneeling', 'lying', 'crouching',
            'squatting', 'seiza', 'wariza', 'indian style', 'jumping',
            'running', 'walking', 'falling', 'dancing', 'sprawled',
            'leaning', 'on back', 'on stomach', 'all fours', 'on one knee',
            'crossed legs', 'hugging own legs', 'stretching',
        )
        picked_pose = next(
            (t.replace('_', ' ') for t in picked
             if any(p in t.replace('_', ' ').lower() for p in POSE_WORDS)),
            None,
        )
        if picked_pose:
            pose_tag = None
        elif comp in CLOSE_FRAMINGS:
            if pose_mode in POSE_MODES:
                compat = [p for p in POSE_MODES[pose_mode] if p in CLOSE_COMPAT_POSES]
                if not meta['is_indoor']:
                    compat = [p for p in compat if p not in ('sitting on windowsill', 'sitting on bed', 'lying on bed')]
                pose_tag = rng.choice(compat) if compat else rng.choice([p for p in CLOSE_COMPAT_POSES if meta['is_indoor'] or p not in ('sitting on windowsill', 'sitting on bed')])
            else:
                base_c = [p for p in CLOSE_COMPAT_POSES if meta['is_indoor'] or p not in ('sitting on windowsill', 'sitting on bed')]
                pose_tag = rng.choice(base_c)
        elif pose_mode in POSE_MODES:
            p_choices = [p for p in POSE_MODES[pose_mode] if meta['is_indoor'] or p not in ('sitting on windowsill', 'sitting on bed', 'lying on bed')]
            pose_tag = rng.choice(p_choices)
        elif pose_mode == 'random':
            m = rng.choice(['standing', 'sitting', 'lying', 'dynamic'])
            p_choices = [p for p in POSE_MODES[m] if meta['is_indoor'] or p not in ('sitting on windowsill', 'sitting on bed', 'lying on bed')]
            pose_tag = rng.choice(p_choices)
        else:
            pose_tag = None

        # 画风文本
        if style_mode in STYLE_POOLS:
            style_text = STYLE_POOLS[style_mode]
        elif style_mode == 'random_multi':
            style_text = STYLE_POOLS[rng.choice(MULTI_TONE_VARIANTS)]
        elif style_mode == 'random':
            style_text = STYLE_POOLS[rng.choice(OTHER_STYLES)]
        elif style_mode == 'none':
            style_text = ''
        else:
            style_text = style.strip()

        # 手动选 poster 模式时移除与之矛盾的 "scene fills the frame" 描述
        if composition_mode == 'poster' and style_text:
            style_text = style_text.replace("detailed environmental background, scene fills the frame, ", "")
            style_text = style_text.replace("detailed environmental background, scene fills the frame", "")
            style_text = style_text.strip(', ').strip()

        # 色调：独立于画风
        if tone_mode == 'random':
            tone_text = TONE_POOLS[rng.choice(TONE_VARIANTS)]
        else:
            tone_text = TONE_POOLS.get(tone_mode, '')

        # 组装正面提示词
        parts = []
        if artist:
            parts.append(artist)
        parts.append(identity.strip())
        if picked:
            parts.append(', '.join(t.replace('_', ' ') for t in picked))
        if scene:
            parts.append(scene)
        if time_of_day:
            parts.append(time_of_day)
        if lighting_boost:
            parts.append(lighting_boost)
        if weather:
            parts.append(weather)
        if item:
            parts.append(item)
        if pose_tag:
            parts.append(pose_tag)

        framing_parts = [comp, angle]
        if gaze:
            framing_parts.append(gaze)
        parts.append(', '.join(framing_parts))
        if composition_extra:
            parts.append(composition_extra)
        if lens:
            parts.append(lens)
        parts.append(QUALITY_WORDS)
        if style_text:
            parts.append(style_text)
        if tone_text:
            parts.append(tone_text)

        positive = ', '.join([p for p in parts if p])

        # 建筑反光强化（仅室外城市/高楼触发，并按昼夜区分）
        if building_boost and scene and not (meta['is_indoor'] or meta['is_space'] or meta['is_underwater']):
            _hay = ' '.join([scene, ' '.join(picked)]).replace('_', ' ').lower()
            if any(re.search(r'(?<![a-z])' + re.escape(h) + r'(?![a-z])', _hay) for h in BUILDING_HINTS):
                if time_kind in ('night', 'twilight') or meta['is_neon']:
                    positive = positive + ', ' + BUILDING_BOOST_NIGHT
                else:
                    positive = positive + ', ' + BUILDING_BOOST_DAY

        # 室外夜间追加排亮负面词
        neg_out = negative or DEFAULT_NEG
        if time_kind == 'night' and not (meta['is_indoor'] or meta['is_space'] or meta['is_underwater']):
            neg_out = neg_out + ', ' + NIGHT_NEG

        # 分辨率倍率收口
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


from .optical_lens import AnimaOpticalLens, AnimaSmartSubjectMask
from .light_composite import AnimaLightComposite
from .clean_plate import AnimaCleanPlatePrep

NODE_CLASS_MAPPINGS = {
    "AnimaChouka": AnimaChouka,
    "AnimaOpticalLens": AnimaOpticalLens,
    "AnimaSmartSubjectMask": AnimaSmartSubjectMask,
    "AnimaLightComposite": AnimaLightComposite,
    "AnimaCleanPlatePrep": AnimaCleanPlatePrep,
}
NODE_DISPLAY_NAME_MAPPINGS = {
    "AnimaChouka": "Anima 抽卡（角色固定）",
    "AnimaOpticalLens": "Anima 真实镜头光学与景深（焦平面）",
    "AnimaSmartSubjectMask": "Anima 智能主体与发光物保护遮罩",
    "AnimaLightComposite": "Anima 物理打光分离与光影融合合成",
    "AnimaCleanPlatePrep": "Anima 防渗色干净底板与手持物保护",
}

WEB_DIRECTORY = "./web"
__all__ = ["NODE_CLASS_MAPPINGS", "NODE_DISPLAY_NAME_MAPPINGS", "WEB_DIRECTORY"]
