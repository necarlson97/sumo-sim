# Ukiyo-e references: sumo prints whose subjects have known height and weight

Reference only, for tracing poses and judging how printmakers drew each build (see `docs/ukiyoe.md`). Not for
reproduction: the modern prints are copyright (the Japan Sumo Association's seal is on them); the museum ones
are mostly public domain, but check each museum's terms before using an image anywhere.

Heights and weights are from each wrestler's English Wikipedia infobox (2026-12-15). Weights are career figures,
not necessarily the weight when the print was made. The roster runs 170-201 cm, 132-236 kg, BMI 40-68;
`scripts/ukiyoe.py` treats the drawing as the median body, 183.5 cm / 155.6 kg (BMI 46).

## The three prints we started from

| Print | Wrestler | cm | kg | BMI | Pose |
|---|---|---|---|---|---|
| Kinoshita Daimon, ca. 1985-90 (Japan Sumo Association) | Hokutoumi (北勝海), 61st yokozuna | 181 | 151 | 46 | standing, front, salt in hand; **the `median_test` drawing** |
| Utagawa Shunsai Toshimasa, 1884-89 ([JSMA, U. of Oregon](https://pages.uoregon.edu/jsmacollections/home/artists/utagawa-shunsai-toshimasa-1866-1913/konishiki-yasokichi.html)) | Konishiki Yasokichi I (小錦八十吉), 17th yokozuna | 168 | 128 | 45 | standing, three-quarter, kesho-mawashi |
| Utagawa Kunisada (Toyokuni III), ca. 1838-52 ([Hara Shobō](https://ukiyo-e.org/image/harashobo/16837_3), [MFA](https://collections.mfa.org/objects/464341)) | Kagamiiwa Hamanosuke (鏡岩濱之助) | ? | ? | | crouched, hands on knees |

Kagamiiwa's size isn't recorded on English Wikipedia; the Japanese page might have it.

## Modern: Kinoshita Daimon's "New Ō-zumō Nishiki-e" (Kyoto Hanga-in, from 1985)

The Japan Sumo Association commissioned these as traditional nishiki-e, with Daimon as artist and separate
carvers and printers. They were sold at the Kokugikan. Most are single full-length figures in the classic
pose, and the subjects are modern wrestlers with well-recorded measurements. The best source for clean scans
is [ukiyo-e.org](https://ukiyo-e.org/), which aggregates artelino and JAODB listings.

| Wrestler | cm | kg | BMI | Print |
|---|---|---|---|---|
| Konishiki (ozeki, Salevaa Atisanoe) | 184 | 287 | **85** | ["The Heaviest"](https://ukiyo-e.org/image/artelino/25261g1), [with Chiyonofuji](https://ukiyo-e.org/image/jaodb/Daimon_Kinoshita-Champion_Sumo_Wrestlers-Konishiki_and_Chiyonofuji-00039983-070102-F12), ["Five Giant Sumo Wrestlers"](https://ukiyo-e.org/image/artelino/28986g1) |
| Musashimaru | 192 | 235 | 64 | [Musashimaru](https://ukiyo-e.org/image/artelino/18004g1) |
| Akebono | 203 | 233 | 57 | [Akebono](https://ukiyo-e.org/image/artelino/26437g1), [with Takanohana](https://ukiyo-e.org/image/artelino/24528g1) |
| Ōnokuni | 189 | 203 (peak 210) | 57 | [Ōnokuni](https://ukiyo-e.org/image/artelino/30135g1) |
| Kitanoumi | 179 | 169 | 53 | [with Chiyonofuji](https://ukiyo-e.org/image/artelino/37150g1), [Kitanoumi](https://ukiyo-e.org/image/artelino/28989g1) |
| Asashio IV, Kotokaze, Hokuten'yū, Wakashimazu | 182 / 184 / 183 / 188 | 175 / 173 / 149 / 122 | 53 / 51 / 44 / 35 | ["Four Wrestlers"](https://ukiyo-e.org/image/artelino/25262g1) (ozeki group): four builds in one print |
| Takanosato | 182 | 159 | 48 | [Takanosato](https://ukiyo-e.org/image/jaodb/Daimon_Kinoshita-No_Series-Champion_Sumo_Wrestler_Takanosato-00040900-070909-F12) |
| Hokutoumi | 181 | 151 | 46 | [Hokutoumi](https://ukiyo-e.org/image/artelino/27450g1), [with Chiyonofuji](https://ukiyo-e.org/image/artelino/26435g1) |
| Takanohana II | 185 | 154 (peak 160) | 45 | [with Akebono](https://ukiyo-e.org/image/artelino/24528g1), [as Takahanada](https://ukiyo-e.org/image/jaodb/Daimon_Kinoshita-Champion_Sumo_Wrestlers-Takahanada-00039984-070102-F12) |
| Futabayama | 179 | 128 | 40 | (series, retrospective) |
| Kashiwado | 188 | 139 | 39 | [Kashiwado](https://ukiyo-e.org/image/artelino/28988g1) |
| Sadanoyama | 182 | 129 | 39 | [Sadanoyama](https://ukiyo-e.org/image/artelino/32140g1) |
| Chiyonofuji | 183 | 126 | 38 | [with Kitanoumi](https://ukiyo-e.org/image/artelino/37150g1) and others above |
| Wakanohana II | 186 | 129 | 37 | [Wakanohana](https://ukiyo-e.org/image/jaodb/Daimon_Kinoshita-Champion_Sumo_Wrestlers-Wakanohana-00039996-070120-F12) |

This one series covers BMI 37-85, past both ends of the roster. Pairs in one print (Chiyonofuji with Konishiki,
Takanohana with Akebono) show how one artist draws two builds side by side, which is exactly what our lean and
heavy templates need. The cleanest three to start from are probably **Chiyonofuji** (lean, 38),
**Hokutoumi** (our median) and **Konishiki** (very heavy, 85), all by one hand.

## Museums: Edo and Meiji prints

The Edo-era wrestlers' sizes are traditional figures (shaku / kan, converted), so they're approximate.

| Wrestler | cm | kg | BMI | Print |
|---|---|---|---|---|
| Ikezuki Geitazaemon (a giant, brought to Edo ~1844) | 227 | ~140 | 27 | [Rijksmuseum print with his full-size hand](https://publicdomainreview.org/product/sumo-wrestler-and-his-hand/) (the print's text gives his size), [1844 print](https://prints.aap.com.au/heritage-images/sumo-wrestler-ikuzuki-geitazaemon-1844-15045372.html); [height study](https://pure.nihon-u.ac.jp/en/publications/a-legendary-sumo-wrestler-with-gigantism-or-acromegaly-the-case-o/) |
| Raiden Tameemon | 197 | 169 | 44 | (no print found yet) |
| Tanikaze Kajinosuke | 189 | 169 | 47 | Shunshō, mid-1780s, standing profile ([Cleveland, public domain](https://www.clevelandart.org/art/111679)); [Asian Art Museum](https://asianart.emuseum.com/objects/17172/the-sumo-wrestler-tanikaze) |
| Onogawa Kisaburō | 176 | 116 | 37 | Shunshō, full length with Uzugafuchi, 1783-84 ([Asian Art Museum](https://asianart.emuseum.com/objects/17168/sumo-wrestlers-of-the-eastern-section-uzugafuchi-and-onog), [Google Arts](https://artsandculture.google.com/asset/sumo-wrestlers-of-the-eastern-section-uzugafuchi-and-onogawa-katsukawa-shunsho-japanese-1726-1792-artist/dAEqbjkuiT2ZIw)) |
| Koyanagi Tsunekichi | 170 | 155 | 54 | Kunisada, 1843-46 ([V&A](https://collections.vam.ac.uk/item/O419305), [Cooper Hewitt](https://collection.cooperhewitt.org/objects/18416589/people)); Kuniyoshi triptych with Kagamiiwa ([Met](https://www.metmuseum.org/art/collection/search/931213)) |
| Shiranui Dakuemon, Tsurugizan Taniemon | 176 / 167 | 135 / 115 | 44 / 41 | Kuniyoshi, ca. 1843, both in one print ([Ronin Gallery](https://www.roningallery.com/sumo-wrestlers-shiranui-dakuemon-center-left-tsurugizan-taniemon-center-right-with-refree-1)) |
| Daidōzan Bungorō (a child giant, aged 7) | ~120 | ~80 | ~56 | Sharaku triptych, 1794 ([MOA Museum](https://www.moaart.or.jp/en/?p=342)) |

## More collections to look through

- **The Met:** open access, public-domain images free to use. Examples: [Shuntei's Tamagaki Gakunosuke IV](https://www.metmuseum.org/art/collection/search/931210), [Inariyama and Matsuozaki](https://www.metmuseum.org/art/collection/search/931209), [Hiodoshi](https://www.metmuseum.org/art/collection/search/931211).
- **V&A:** a large Japanese print collection, with an article, [Fame and fashion: sumo wrestling in Japanese woodblock prints](https://www.vam.ac.uk/articles/fame-and-fashion-sumo-wrestling-in-japanese-woodblock-prints). It holds Shuntei's [Kagamiiwa Hamanosuke, 1813](https://collections.vam.ac.uk/item/O424131/wrestler-kagamiiwa-hamanosuke-woodblock-print-katsukawa-shuntei) (an earlier Kagamiiwa) and Kunimori II's [Yokozuna Hidenoyama](https://collections.vam.ac.uk/item/O419499/yokozuna-hidenoyama-raigoro-woodblock-print-utagawa-kunimori-ii/).
- **Ritsumeikan ARC Ukiyo-e Portal and its [Sumo Digital Institute](https://www.arc.ritsumei.ac.jp/e/news/pc/009145.html):** many sumo-e, searchable through [JapanSearch](https://jpsearch.go.jp/en/item/arc_nishikie-RV_1353_1052). The Kojima collection has banzuke from 1742-2006, which can give a wrestler's rank in the year of a print.
- **[Kuniyoshi Project: Sumō Wrestler Prints](https://www.kuniyoshiproject.com/Sumo%20Wrestler%20Prints,%20Part%20I.htm)**, **[JSMA, University of Oregon](https://pages.uoregon.edu/jsmacollections/home/artists/utagawa-shunsai-toshimasa-1866-1913/iyo-asashio-taro.html)** (Toshimasa's Meiji series, Asashio Tarō I), **[Brooklyn Museum](https://www.brooklynmuseum.org/objects/109756)**, **[Rijksmuseum](https://www.rijksmuseum.nl/en/collection/RP-P-1995-296)**, **MFA Boston** (the Bigelow gift).
- **Size records:** [List of the heaviest sumo wrestlers](https://en.wikipedia.org/wiki/List_of_the_heaviest_sumo_wrestlers) and the [Japan Sumo Association's profiles](https://www.sumo.or.jp/EnSumoDataRikishi/profile/2320), for subjects not listed here.
