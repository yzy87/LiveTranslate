# 評測結果：gpu-qwen3-4b-instruct

- 日期：2026-12-15
- 機器：CPU：Intel(R) Core(TM) Ultra 7 265K；GPU：NVIDIA GeForce RTX 5060 Ti
- 裝置：cuda；辨識：`whisper-large-v3-turbo`；翻譯：`Qwen3-4B-Instruct-2507-Q4_K_M.gguf`
- 資料：FLEURS 英文測試集隨機 100 句（seed=0），中文參考譯文為 FLEURS `cmn_hans_cn` 轉繁體

| 指標 | 數值 | 說明 |
|---|---|---|
| 辨識錯字率 WER | 5.1% | 越低越好；數字寫法（100% vs one hundred percent）也算錯 |
| 翻譯 chrF（端到端） | 27.5 | 辨識結果再翻譯，對照參考譯文；0–100，越高越好 |
| 翻譯 chrF（只看翻譯） | 29.0 | 用標準英文翻譯，排除辨識錯誤 |
| 每句辨識時間（平均） | 0.22 秒 | |
| 每句翻譯時間（平均） | 0.27 秒 | |
| 端到端延遲 中位數 / P90 | 0.47 / 0.66 秒 | 30 句照實際速度播放，從說完到字幕出現 |
| 翻譯失敗 | 0 次 | |

## 範例（前 8 句）

| 英文原文 | 辨識結果 | 參考譯文 | 本程式譯文 |
|---|---|---|---|
| The other nominations include Best Picture, Director, Cinematography, Costume Design, Film-editing, Original Score, Production Design, Sound Editing, Sound Mixing and Original Screenplay. | The other nominations include Best Picture, Director, Cinematography, Costume Design, Film Editing, Original Score, Production Design, Sound Editing, Sound Mixing, and Original Screenplay. | 其他提名包括最佳影片、最佳導演、最佳攝影、最佳服裝設計、最佳電影剪輯、最佳原創配樂、最佳藝術指導、最佳音效剪輯、最佳混音和最佳原創劇本。 | 其他提名專案包括最佳影片、最佳導演、最佳攝影、最佳服裝設計、最佳電影剪輯、原創樂隊、最佳美術設計、最佳音效剪輯、最佳音效混音，以及原創劇本。 |
| Elements like calcium and potassium are considered metals. Of course, there are also metals like silver and gold. | Elements like calcium and potassium are considered metals. Of course there are also metals like silver and gold. | 鈣、鉀等元素屬於金屬，銀和金等元素當然也是金屬。 | 像鈣和鉀這樣的元素被視為金屬。當然，銀和金也是金屬。 |
| After the dam was built in 1963, the seasonal floods that would spread sediment throughout the river were halted. | After the dam was built in 1963, the seasonal floods that would spread sediment throughout the river were halted. | 1963 年大壩建成後，季節性洪水被控制住了，沉積物不再衝散到河流裡。 | 1963年大壩興建後，原本會隨季節性洪水將沉積物散佈至河川的現象便停止了。 |
| The surface of the Moon is made of rocks and dust. The outer layer of the Moon is called the crust. | The surface of the moon is made of rocks and dust. The outer layer of the moon is called the crust. | 月球的表面由岩石和灰塵組成。月球的外層叫做地殼。 | 月球的表面由岩石和塵土組成。月球的外層稱為地殼。 |
| The central authority of the church had been in Rome for over a thousand years and this concentration of power and money led many to question whether this tenet was being met. | The central authority of the church has been in Rome for over a thousand years, and this concentration of power and money led to many to question whether this tenant was being met. | 教會中央集權制在羅馬存在了一千多年，這種權力和金錢的集中讓許多人開始質疑，他們是否遵守了這一信條。 | 天主教會的中央權力長達千年皆位於羅馬，這股權力與財富的集中，讓許多人開始質疑，這樣的狀況是否真正符合教會的使命。 |
| Cochamó Valley - Chile's premier climbing destination, known as the Yosemite of South America, with a variety of granite big walls and crags. | Chocamo Valley, Chile's premier climbing destination, known as the Yosemite of South America, with a variety of granite big walls and crags. | 智利首選登山目的地科茶莫山谷 (Cochamó Valley) 被稱為南美洲的優勝美地 (Yosemite)，這裡有各式各樣的花崗岩大石壁和峭壁。 | 智利的攀巖聖地恰卡莫谷，被譽為南美洲的「優勝美地」，擁有各式各樣的花崗巖大牆與巖壁。 |
| It was ruled by the "Vichy" French. These were French people who had made peace with the Germans in 1940 and worked with the invaders instead of fighting them. | It was ruled by the V.C. French. These were French people who made peace with the Germans in 1940 and worked with the invaders instead of fighting them. | 它由“維希”法國人統治。這些法國人在 1940 年與德國人達成了和平協議，不反抗侵略者，而是和他們合作。 | 該地由V.C.法國人統治。這些是1940年與德國簽訂和約的法國人，選擇與入侵者合作，而非抵抗他們。 |
| Large areas further north are quite sparsely populated and some is nearly uninhabited wilderness. | Large areas further north are quite sparsely populated and some is nearly uninhabited wilderness. | 再往北的廣袤地區人煙稀少，有些地方是杳無人煙的荒野。 | 更北面的廣大區域人煙稀少，有些地方幾乎是無人居住的荒野。 |
