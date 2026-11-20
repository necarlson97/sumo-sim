extends RefCounted
## Made-up kenshō sponsors for sponsor_flag.gd: [English, kanji]. The English
## is kept to three short words (a word a column on the banner); the kanji
## (Yuji Syuku has them all) runs down the banner's right edge.

const PRODUCTS := [
	["KUMO SAKE", "雲酒"],
	["CARP RICE", "鯉米"],
	["LANTERN TEA", "提灯茶"],
	["SEVEN WAVES", "七波"],
	["FIRE TURTLE", "火亀"],
	["PEARL SOY", "真珠醤油"],
	["IRON KETTLE", "鉄瓶"],
	["MOON NOODLE", "月麺"],
	["PINE MISO", "松味噌"],
	["CRANE BEER", "鶴麦酒"],
	["PLUM CANDY", "梅飴"],
	["FOX UDON", "狐饂飩"],
	["OCEAN SALT", "海塩"],
	["GOLD RADISH", "金大根"],
	["SNOW TOFU", "雪豆腐"],
	["BEAN BUNS", "餡饅"],
	["COPPER BANK", "銅貨銀行"],
	["HARBOR SHIPS", "港海運"],
	["DRAGON BATTERY", "龍電池"],
	["OWL GLASSES", "梟眼鏡"],
	["BAMBOO MATS", "竹畳"],
	["MOUNTAIN WATER", "山水"],
	["CHERRY SOAP", "桜石鹸"],
	["STORM UMBRELLA", "嵐傘"],
	["WILLOW PAPER", "柳紙"],
	["STONE BRIDGE CO", "石橋組"],
	["HAPPY OYSTER", "幸牡蠣"],
	["THUNDER SODA", "雷炭酸"],
	["SILK THREAD", "絹糸"],
	["CLOUD BEDS", "雲布団"],
	["NINE TAILS CURRY", "九尾カレー"],
	["LUCKY CAT CLOCKS", "招猫時計"],
	["ROYAL EEL", "王鰻"],
	["GREEN FROG GUM", "青蛙ガム"],
	["WHITE HERON", "白鷺保険"],
	["EAST WIND RAIL", "東風鉄道"],
	["SPARROW TAXI", "雀タクシー"],
	["SPRING EGGS", "温泉卵"],
	["BOAR HAM", "猪ハム"],
	["GINGER FIZZ", "生姜泡"],
	["NIGHT MARKET", "夜市"],
	["MANY YEARS", "万年"],
	["KAPPA PICKLES", "河童漬"],
	["OX TRACTORS", "牛耕機"],
	["SWIFT SANDALS", "速草履"],
	["ORANGE GROVE", "蜜柑園"],
	["CHESTNUT CAKE", "栗菓子"],
	["BREAM FEAST", "鯛宴"],
	["MOSS TEA", "苔茶"],
	["BIG BELLY RAMEN", "太鼓腹拉麺"],
	["SALT PLUMS", "梅干"],
	["SQUID CRISPS", "烏賊煎餅"],
	["PEONY SCENT", "牡丹香水"],
	["AMBER COMBS", "琥珀櫛"],
	["DAWN MILK", "暁牛乳"],
	["COMET FIREWORKS", "彗星花火"],
	["MAPLE HONEY", "楓蜜"],
	["YUZU PONZU", "柚子酢"],
	["HONEST BROOMS", "正直箒"],
	["JADE PILLOWS", "翡翠枕"],
	["HERON SOCKS", "鷺足袋"],
	["TEN WINDS FANS", "十風扇子"],
	["RED DRUM SAUCE", "赤太鼓醤"],
	["SHRINE BELL MINTS", "鈴薄荷"],
]


## `n` of them, all different while there are enough (then round again), in an
## order from `seed`: ["ENGLISH", "漢字"] each.
static func pick(n: int, seed: int) -> Array:
	var rng := RandomNumberGenerator.new()
	rng.seed = seed
	var deck: Array = []
	var out: Array = []
	for i in n:
		if deck.is_empty():
			deck = PRODUCTS.duplicate()
			for k in range(deck.size() - 1, 0, -1):
				var j := rng.randi_range(0, k)
				var tmp = deck[k]
				deck[k] = deck[j]
				deck[j] = tmp
		out.append(deck.pop_back())
	return out
