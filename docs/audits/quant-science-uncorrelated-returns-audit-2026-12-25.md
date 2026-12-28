# Audyt: Quant Science — „uncorrelated returns”, Pearson i klastry

Data audytu: 25 grudnia 2026  
Źródło: Threads @quantscience_, post z 25 grudnia 2026 i jego kontynuacja w odpowiedziach.  
Zakres: czy i które aspekty warto wdrożyć w projektach Mateusza, zwłaszcza Sniper/scalping i dashboardzie. Research only; to nie jest rekomendacja transakcyjna.

![Mapa korelacji Sniper 12 i zależność przykładu z posta od okna](correlation-clustering-audit-2026-12-25.png)

## Werdykt w jednym zdaniu

**Warto wdrożyć ideę jako pomiar ekspozycji klastrowej i limit ryzyka korelacyjnego, ale nie jako generator sygnału, punkty do score, twardy gate ani przepis na wybór czterech akcji.**

Najbardziej wartościowy transfer do obecnego projektu to proponowany **shadow H: adnotacja „który to równoległy sygnał w tym samym klastrze i kierunku”**, przy niezmienionym ledgerze głównym. Powód jest konkretny: obecna watchlista Snipera zachowuje się intraday głównie jak jeden czynnik rynkowy o różnych betach, a ledger zawiera wiele nakładających się sygnałów w tym samym kierunku.

## Co pokazuje post

Post odwołuje się do zasady przypisywanej Rayowi Dalio: szukać nieskorelowanych strumieni zwrotu. Procedura w wątku jest prosta:

1. pobrać ceny z Yahoo Finance;
2. policzyć stopy zwrotu w pandas;
3. użyć Riskfolio `plot_clusters` — Pearson i Ward linkage — aby otrzymać dendrogram/heatmapę;
4. wybierać instrumenty z różnych, słabo skorelowanych „bucketów”; jako przykład zestawiono GLD/TSLA/NVDA/AXP z AAPL/MSFT/NVDA/GOOG;
5. przejść do promocji algorytmicznego tradingu i bezpłatnego warsztatu 7 stycznia.

Uniwersum na grafice to GLD, TSLA, PANW, NVDA, AAPL, ^GSPC, MSFT, GOOG, AXP i DIS. Sam `plot_clusters` jest narzędziem wizualizacji klastrów, a nie kompletną metodą alokacji. Dalio mówi o około 15 **dobrych**, nieskorelowanych strumieniach zwrotu, zbalansowanych pod względem ryzyka — post upraszcza to do kilku akcji wybranych z dendrogramu i pomija warunek „dobrych”, wagi, zmienność oraz rebalancing.

## Test 1: przykład z posta zależy od okna

Policzyłem dzienne stopy z cen skorygowanych Yahoo do zamknięcia 24 grudnia 2026. Portfele poniżej są równoważone i codziennie rebalansowane wyłącznie na potrzeby porównania ryzyka; bez kosztów i podatków.

| Okno | GLD/TSLA/NVDA/AXP: śr. korelacja | AAPL/MSFT/NVDA/GOOG: śr. korelacja | Zmienność roczna: zestaw „zdywersyfikowany” | Zmienność roczna: tech |
|---|---:|---:|---:|---:|
| 6M | 0,32 | 0,21 | 32,0% | 28,1% |
| 1Y | 0,28 | 0,21 | 28,2% | 24,6% |
| 3Y | 0,24 | 0,35 | 28,2% | 25,1% |
| 5Y | 0,26 | 0,50 | 29,5% | 28,6% |

Wnioski:

- Twierdzenie przykładu działa w oknach 3Y i 5Y, ale **nie w ostatnich 6M i 1Y**: wtedy zestaw GLD/TSLA/NVDA/AXP ma wyższą średnią korelację i wyższą zmienność niż zestaw technologiczny.
- Niższa korelacja nie wystarcza. TSLA i NVDA mają na tyle wysoką zmienność, że przy równych wagach dolarowych dominują ryzyko portfela. W 1Y odwrotne ważenie zmiennością obniża zmienność zestawu „zdywersyfikowanego” z 28,2% do 24,4%, ale zestaw tech nadal ma 22,1%.
- „Nieskorelowany” nie znaczy „dobry”. Dywersyfikacja zmniejsza wariancję wokół średniej; nie tworzy dodatniej wartości oczekiwanej z aktywów lub strategii o ujemnej wartości oczekiwanej.
- GLD nie jest obecnie automatycznym hedge’em: korelacja GLD–SPY wyniosła około 0,40 w dziennym oknie 1Y i 0,44 dla stóp 5-minutowych z ostatnich 21 sesji. W dniach o najwyższej zmienności intraday z ostatnich 60 sesji było to około 0,53.

## Test 2: watchlista Snipera to głównie jeden czynnik

Dla 12 tickerów Snipera — SPY, QQQ, IWM, AAPL, MSFT, NVDA, AMZN, GOOGL, META, TSLA, AMD, MU — policzyłem synchroniczne logarytmiczne stopy 5-minutowe z sesji regularnej, bez stopy overnight.

- Ostatnie 21 sesji: średnia korelacja par **0,54**, pierwsza składowa główna **około 59%** wariancji macierzy korelacji, efektywna liczba zakładów około **2,7 z 12**.
- Ostatnie 60 sesji: średnia korelacja par **0,51**, PC1 około **57%**, efektywna liczba zakładów około **2,9 z 12**.
- Po usunięciu liniowej ekspozycji na SPY średnia korelacja reszt pozostałych 11 tickerów jest bliska zeru: około **0,03 intraday** i **-0,01 dziennie w 1Y**. To znaczy, że większość obserwowanej korelacji wyjaśnia jeden czynnik rynkowy; klastry są w dużej mierze kubełkami bety, a nie niezależnymi źródłami zwrotu.
- Klastry Ward z danych sprzed startu forward testu, przy k=4: **[SPY/QQQ/IWM/NVDA/AMD/MU], [AAPL], [MSFT/AMZN/GOOGL/META], [TSLA]**. AAPL i TSLA jako singletony nie są „nieskorelowane” — ich korelacje ze SPY w ostatnich 21 sesjach to odpowiednio około 0,59 i 0,57; są tylko mniej podobne do pozostałych niż członkowie większych grup.
- Korelacje rosną w stresie intraday: w kwintylu dni o najwyższej zrealizowanej zmienności SPY z ostatnich 60 sesji średnia korelacja Sniper 12 wyniosła **0,67**, wobec **0,27** w kwintylu najspokojniejszym. W dniach spadkowych było to 0,56, a wzrostowych 0,46.
- Dzienne korelacje też są niestabilne: krocząca 63-sesyjna średnia korelacja par Sniper 12 w ostatnich 3 latach wahała się od **0,25 do 0,82**, mediana 0,42, najnowsza wartość 0,54.

To jest najważniejszy wynik audytu: **12 tickerów nie oznacza 12 niezależnych zakładów**. Przy jednoczesnych sygnałach w tym samym kierunku ryzyko jest bliższe kilku zakładom czynnikowym, czasem jednemu dużemu zakładowi na kierunek rynku.

## Test 3: ledger już pokazuje koncentrację

Forward ledger od 14 do 24 grudnia 2026 zawiera 182 zamknięte sygnały w 9 sesjach, średnio 20,2 na sesję, maksymalnie 37 jednego dnia. Dwa najlepsze dni, 14 i 17 grudnia, dały łącznie +24,03R przy łącznym wyniku +21,36R przed kosztami opcji; pozostałe sesje sumują się więc do wyniku ujemnego. To nie dowodzi braku edge’u, ale pokazuje, że wynik jest zdominowany przez dni klastrowe.

Częstość ekspozycji, liczona wyłącznie jako diagnostyka częstości, bez R dla flagowanych sygnałów i bez strojenia reguły na wyniku:

- 139 ze 182 sygnałów, czyli 76,4%, było co najmniej trzecim sygnałem w tym samym kierunku w oknie 60 minut.
- Przy klastrach ustalonych na danych sprzed 14 grudnia 99 sygnałów, czyli 54,4%, było co najmniej trzecim sygnałem w tym samym klastrze i kierunku w oknie 60 minut.
- 72 sygnały, czyli 39,6%, miały co najmniej jeden wcześniejszy, nadal otwarty sygnał w tym samym klastrze i kierunku; 37 sygnałów, czyli 20,3%, miało co najmniej dwa takie sygnały, więc były co najmniej trzecią równoległą ekspozycją klastrową.

Ostatnia definicja nadaje się na flagę shadow H: jest wystarczająco częsta, aby zebrać próbę, i bezpośrednio mierzy równoległe ryzyko, a nie tylko liczbę alertów.

## Błędy, braki i ryzyka metody z posta

1. **Mylenie wizualizacji z decyzją.** Dendrogram pokazuje podobieństwo historycznych stóp. Nie mówi, ile kupić, kiedy rebalansować, jaki jest oczekiwany zwrot ani czy instrument pasuje do strategii.
2. **Brak okna i stabilności.** W tekście wątku nie ma jednoznacznego okresu estymacji ani testu, czy klastry przetrwają inne okno, Spearman zamiast Pearsona, bootstrap lub dane out-of-sample. Przykład powyżej zmienia znak wniosku między 1Y a 3Y.
3. **Pearson to tylko zależność liniowa.** Jest wrażliwy na obserwacje skrajne i nie opisuje zależności ogonowej. Spearman dał tu podobne średnie, więc nie jest głównym problemem; większym problemem jest niestabilność reżimu i horyzont.
4. **Zły horyzont dla scalping.** Dzienne korelacje portfela nie opisują współruchu 5-minutowego, nakładania się pozycji ani ryzyka w obrębie jednej sesji. Dla Snipera właściwe są stopy 5–15 minut, beta do SPY/QQQ, PC1 i liczba równoległych ekspozycji.
5. **Uniwersum jest ręcznie wybrane i wewnętrznie zależne.** ^GSPC zawiera między innymi AAPL, MSFT, NVDA i Alphabet, więc indeks i jego składniki podwójnie liczą ten sam czynnik. GLD jest ETF-em, ^GSPC nie jest bezpośrednio handlowalnym instrumentem, a GOOG/GOOGL to różne klasy akcji tej samej spółki.
6. **Brak wag i ryzyka.** Równe dolary w TSLA/NVDA i AXP/GLD nie są równym ryzykiem. Bez inverse-vol, risk parity, HRP/HERC albo limitu ryzyka klastra „różne buckety” mogą nadal dać portfel zdominowany przez dwa najbardziej zmienne aktywa.
7. **Opcje zmieniają korelację P&L.** Dla długich opcji na XTB wspólne theta, IV crush, spread i markup mogą powodować jednoczesne straty nawet przy słabiej skorelowanych instrumentach bazowych. Korelacja underlying nie jest korelacją wyniku opcji; trzeba też patrzeć na DTE, IV rank i koncentrację expiry.
8. **Funnel sprzedażowy.** Wątek kończy się warsztatem i sugestią, że algorytmy dają edge. To nie jest dowód skuteczności metody. Ta sama treść była wcześniej publikowana w innych kanałach autora, więc post z 25 grudnia należy traktować jako recykling materiału edukacyjno-promocyjnego, nie nowy wynik badawczy.

## Co warto wdrożyć — ranking

| Aspekt | Werdykt | Uzasadnienie |
|---|---|---|
| Adnotacja ekspozycji klastrowej przy sygnale, shadow H | **Tak, jako następny pomiar** | Bezpośrednio adresuje znaną słabość ledgera; tanie, falsyfikowalne, nie zmienia ledgera głównego. |
| Panel korelacji w dashboardzie: heatmapa 5m i dzienna, PC1, efektywne zakłady, beta, aktualna ekspozycja klastra | **Tak, jeśli połączony z decyzją ryzyka** | Sama heatmapa jest dekoracją; wartość daje dopiero licznik równoległych sygnałów i budżet ryzyka. |
| Limit ryzyka na klaster/kierunek przy realnym sizingu | **Tak jako zasada ryzyka, po pomiarze** | Nawet bez różnicy expectancy korelacja zwiększa wariancję i drawdown; nie trzeba udowadniać alpha, aby ograniczać koncentrację. |
| Screening kandydatów spoza obecnej watchlisty, np. TLT, XLE, XLV, GLD | **Ostrożnie, osobny test** | Mogą obniżyć korelację, ale najpierw płynność opcji, dostępność na XTB, spread, zachowanie skanera i edge na tym instrumencie. Niska korelacja sama nie wystarcza. |
| HRP/HERC/NCO dla portfela długoterminowego | **Później, jeśli powstanie portfel wieloaktywowy** | To właściwe rozszerzenie Riskfolio, ale wymaga wag, ograniczeń, rebalancingu i danych o pozycjach; nie pasuje do obecnego scalpingowego ledgera. |
| Punkty do score za „niski klaster” albo twardy gate blokujący sygnały | **Nie** | Dodawałoby kolejną skorelowaną składową do już inflacyjnego score i usuwało dane potrzebne do uczciwego testu. |
| Wybór GLD/TSLA/NVDA/AXP jako „portfela Dalio” | **Nie** | Przykład jest zależny od okna, niezbalansowany ryzykiem i nie spełnia warunku 15 dobrych strumieni zwrotu. |
| Dodanie zależności Riskfolio tylko do wykresu | **Nie** | Obecny stack scipy/matplotlib wystarcza do Pearsona, Warda, PC1 i heatmapy; mniej zależności i pełna kontrola definicji. |

## Proponowany shadow H — dokładna definicja

Cel: zmierzyć, czy kolejne równoległe sygnały w tym samym klastrze i kierunku są gorsze lub bardziej ryzykowne, bez zmiany ledgera głównego, progu 9/13 i shadow A–G.

- Klastry zamrozić przed pierwszym sygnałem H na podstawie danych sprzed startu, na przykład 60 sesji stóp 5-minutowych; wersjonować definicję i nie zmieniać jej w trakcie próby.
- Przy zapisie sygnału zapisać: `cluster_id`, liczbę wcześniejszych nadal otwartych sygnałów w tym samym klastrze i kierunku, liczbę sygnałów w tym samym klastrze i kierunku z ostatnich 60 minut oraz status unknown, jeśli stanu otwartych sygnałów nie da się ustalić.
- Flaga główna: co najmniej **dwa** wcześniejsze nadal otwarte sygnały w tym samym klastrze i kierunku, czyli bieżący jest co najmniej trzecią równoległą ekspozycją.
- Hipoteza zapisana przed startem: flagowane sygnały będą miały gorszą expectancy i/lub większy wkład w najgorsze dni niż nieflagowane, po grupowaniu po dniach, a nie traktowaniu każdego sygnału jako niezależnego.
- Ocena po co najmniej 30 sesjach i około 50 flagowanych sygnałach; raportować evaluated/flagged/unknown, expectancy, udział TP1/SL, najgorszy dzień i wynik po usunięciu najlepszego dnia.
- Podczas testu: żadnych punktów do score, żadnego blokowania, żadnej zmiany sizingu w ledgerze. Jeśli hipoteza się potwierdzi, osobnym krokiem może być cap ryzyka klastra albo mniejszy rozmiar dla trzeciej i kolejnej ekspozycji, testowany jako kolejna zmiana, nie wstecznie.

Uwaga: limit koncentracji przy prawdziwych pieniądzach może być uzasadniony samą wariancją, nawet jeśli flagowane sygnały nie okażą się gorsze w expectancy. Shadow H testuje jakość kolejnych sygnałów; budżet ryzyka klastra jest osobną decyzją zarządzania kapitałem.

## Kandydaci dywersyfikujący — tylko do dalszej weryfikacji

Korelacje ze SPY, dane do 24 grudnia 2026:

| Instrument | Dziennie 1Y | 5-min ostatnie 21 sesji | Komentarz |
|---|---:|---:|---|
| TLT | 0,10 | -0,43 | Najsilniejszy kandydat antykorelacyjny intraday w tym oknie, ale reżim stóp procentowych może go odwrócić; niska zmienność oznacza inne zachowanie opcji. |
| XLE | -0,10 | 0,36 | Dziennie słaba korelacja, intraday nadal dodatnia; sektor energetyczny ma własne skoki surowcowe. |
| XLV | 0,26 | 0,41 | Umiarkowana dywersyfikacja, ale nie niezależność. |
| GLD | 0,40 | 0,44 | W obecnym reżimie nie jest hedge’em intraday. |
| XLF | 0,59 | 0,71 | Za blisko czynnika rynkowego, aby rozwiązać problem Snipera. |

Nie rekomenduję dodawania tych tickerów do skanera wyłącznie na podstawie tabeli. Najpierw trzeba sprawdzić dostępność i płynność opcji na XTB, spready, expiry, zachowanie poziomów skanera na ETF-ach sektorowych/obligacyjnych oraz to, czy sygnały na nich mają jakąkolwiek wartość oczekiwaną po kosztach.

## Metodologia i ograniczenia audytu

- Źródło cen: darmowy, nieoficjalny endpoint Yahoo Finance, ten sam typ źródła co obecny skaner. Dzienne ceny skorygowane; intraday ceny regularnej sesji.
- Dzienne okna kończą się 24 grudnia 2026: 126, 252, 756 i 1254 stopy. Intraday: logarytmiczne stopy 5-minutowe, bez overnight, ostatnie 21 i 60 sesji.
- Klastry: odległość sqrt(2(1-rho)) i Ward linkage. Efektywna liczba zakładów: participation ratio wartości własnych macierzy korelacji.
- Ledger: forward, 14–24 grudnia 2026, R na instrumencie bazowym przed premią opcji, spreadem, slippage i markupem. Retrospektywna część ledgera to wyłącznie częstość flagi, bez obliczania R flagowanych sygnałów, aby nie stroić reguły na znanym wyniku.
- Korelacje warunkowe na dniach wysokiej/niskiej zmienności są opisowe. Nie użyłem korelacji na skrajnych barach SPY jako dowodu, ponieważ obcięcie rozkładu zmiennej warunkującej mechanicznie zmienia korelację.

## Źródła

- Post i wątek Quant Science na Threads, 25 grudnia 2026.
- Dokumentacja Riskfolio-Lib dla `plot_clusters`: wizualizacja klastrów z wyborem miary współzależności i linkage.
- Investopedia, wypowiedź Dalio o 15 dobrych, nieskorelowanych strumieniach zwrotu zbalansowanych ryzykiem.
- Własne obliczenia na danych Yahoo i forward ledgerze Snipera, opisane powyżej.

## Status wdrożenia

Mateusz wybrał shadow H 25 grudnia 2026. Wdrożono go tego samego dnia w żywym ścieżce skanera (`cluster_exposure.py` + `live_forward.py`), od sesji 28 grudnia 2026, z klastrami zamrożonymi jako `h_clusters_v1_2026-12-25`: index_semis = SPY/QQQ/IWM/NVDA/AMD/MU, AAPL osobno, mega_tech = MSFT/AMZN/GOOGL/META, TSLA osobno. Adnotacja `shadow_h`/`shadow_h_detail` jest zapisywana przy sygnale i odświeżana po każdym pełnym przebiegu skanera dla bieżącej sesji oraz sesji dotkniętych przez nowo zapisane, w tym spóźnione, sygnały, aby kolejność przetwarzania symboli nie zmieniała wyniku. Wcześniejsze sygnały nie są reklasyfikowane, ledger główny, próg 9/13, sizing i shadow A–G są bez zmian, nic nie jest blokowane. Codzienne podsumowanie 22:15 i intraday hook raportują flagę H oraz evaluated/not-flagged/unknown, sesje i porównanie z sygnałami nieflagowanymi. Weryfikacja przy wdrożeniu: 69 testów przechodzi, `--stats-only` pokazuje H z zerami i zakresem od 2026-12-28, forward ledger bez zmian: 182 sygnały, +21,357R przed kosztami opcji.
