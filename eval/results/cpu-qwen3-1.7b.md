# 評測結果：cpu-qwen3-1.7b

- 日期：2026-12-15
- 機器：CPU：Intel(R) Core(TM) Ultra 7 265K；GPU：NVIDIA GeForce RTX 5060 Ti
- 裝置：cpu；辨識：`small`；翻譯：`Qwen3-1.7B-Q4_K_M.gguf`
- 資料：FLEURS 英文測試集隨機 100 句（seed=0），中文參考譯文為 FLEURS `cmn_hans_cn` 轉繁體

| 指標 | 數值 | 說明 |
|---|---|---|
| 辨識錯字率 WER | 6.0% | 越低越好；數字寫法（100% vs one hundred percent）也算錯 |
| 翻譯 chrF（端到端） | 23.0 | 辨識結果再翻譯，對照參考譯文；0–100，越高越好 |
| 翻譯 chrF（只看翻譯） | 25.6 | 用標準英文翻譯，排除辨識錯誤 |
| 每句辨識時間（平均） | 1.11 秒 | |
| 每句翻譯時間（平均） | 0.61 秒 | |
| 端到端延遲 中位數 / P90 | 1.62 / 1.96 秒 | 30 句照實際速度播放，從說完到字幕出現 |
| 翻譯失敗 | 0 次 | |

## 範例（前 8 句）

| 英文原文 | 辨識結果 | 參考譯文 | 本程式譯文 |
|---|---|---|---|
| The other nominations include Best Picture, Director, Cinematography, Costume Design, Film-editing, Original Score, Production Design, Sound Editing, Sound Mixing and Original Screenplay. | The other nominations include Best Picture, Director, Cinematography, Costume Design, Film Editing, Original Score, Production Design, Sound Editing, Sound Mixing, and Original Screenplay. | 其他提名包括最佳影片、最佳導演、最佳攝影、最佳服裝設計、最佳電影剪輯、最佳原創配樂、最佳藝術指導、最佳音效剪輯、最佳混音和最佳原創劇本。 | 其他提名包括最佳影片、導演、攝影、服裝設計、剪輯、原創配樂、製作設計、音效剪輯、音效混音及原創劇本。 |
| Elements like calcium and potassium are considered metals. Of course, there are also metals like silver and gold. | Elements like calcium and potassium are considered metals. Of course there are also metals like silver and gold. | 鈣、鉀等元素屬於金屬，銀和金等元素當然也是金屬。 | 元素如鈣和鉀被視為金屬。當然也還有金屬如銀和黃金。 |
| After the dam was built in 1963, the seasonal floods that would spread sediment throughout the river were halted. | After the dam was built in 1963, the seasonal floods that would spread sediment throughout the river were halted. | 1963 年大壩建成後，季節性洪水被控制住了，沉積物不再衝散到河流裡。 | 1963年建成大壩後，原本會將泥沙攜帶於河流中氾濫的季節性洪水得到了控制。 |
| The surface of the Moon is made of rocks and dust. The outer layer of the Moon is called the crust. | The surface of the moon is made of rocks and dust. The outer layer of the moon is called the crust. | 月球的表面由岩石和灰塵組成。月球的外層叫做地殼。 | 月球表面由岩石和塵埃構成。月球外層稱為地殼。 |
| The central authority of the church had been in Rome for over a thousand years and this concentration of power and money led many to question whether this tenet was being met. | The central authority of the church has been in Rome for over a thousand years, and this concentration of power and money led to me to question whether this tenant was being met. | 教會中央集權制在羅馬存在了一千多年，這種權力和金錢的集中讓許多人開始質疑，他們是否遵守了這一信條。 | 教會的中央權力自一千年前以來一直位於羅馬，這種權力與財富的集中讓我懷疑這位租客是否被妥善照顧。 |
| Cochamó Valley - Chile's premier climbing destination, known as the Yosemite of South America, with a variety of granite big walls and crags. | Chocomo Valley, Chile's premier climbing destination, known as the Yosemite of South America, with a variety of granite big walls and crags. | 智利首選登山目的地科茶莫山谷 (Cochamó Valley) 被稱為南美洲的優勝美地 (Yosemite)，這裡有各式各樣的花崗岩大石壁和峭壁。 | Chocomo Valley, 晉紹於南美洲的頂級攀巖勝地，被譽為南美洲的 Yosemite，擁有各式各樣的花崗巖大壁和巖場。 |
| It was ruled by the "Vichy" French. These were French people who had made peace with the Germans in 1940 and worked with the invaders instead of fighting them. | It was ruled by the V.C. French. These were French people who made peace with the Germans in 1940 and worked with the invaders instead of fighting them. | 它由“維希”法國人統治。這些法國人在 1940 年與德國人達成了和平協議，不反抗侵略者，而是和他們合作。 | 它由弗朗斯（V.C. French）統治。這些人是1940年與德國和解的法國人，並與入侵者合作而非與他們對抗。 |
| Large areas further north are quite sparsely populated and some is nearly uninhabited wilderness. | Large areas further north are quite sparsely populated and some is nearly uninhabited wilderness. | 再往北的廣袤地區人煙稀少，有些地方是杳無人煙的荒野。 | 大型北方地區人口稀少，一些地區幾乎是未開發的原始森林。 |
