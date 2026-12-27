<#
.SYNOPSIS
  Zero-dependency Windows PowerShell 5.1 fallback data updater for market_dashboard.
  Fetches major indices (TOPIX ETF first, Nikkei 225 second, no NY Dow), TOPIX chart
  time-series, TOPIX Core30 + TOPIX-17 sector ETFs, watchlist.json quotes, and RSS
  news feeds, writing UTF-8 (no BOM) `market_data.js` matching `update_data.py`.
#>

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

$StopWatch = [System.Diagnostics.Stopwatch]::StartNew()
$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$OutPath = Join-Path $ScriptDir "market_data.js"
$WatchlistPath = Join-Path $ScriptDir "watchlist.json"
$JstOffset = [TimeSpan]::FromHours(9)
$NowJst = [DateTimeOffset]::UtcNow.ToOffset($JstOffset)
$UserAgent = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
$YahooHosts = @("query1.finance.yahoo.com", "query2.finance.yahoo.com")
$MaxSparklinePoints = 28
$MaxItemsPerFeed = 18
$MaxTotalNews = 150
$DefaultGeminiModel = "gemini-3.5-flash-lite"

$IndicesConfig = @(
    @{
        id="topix"; name="TOPIX (連動ETF 1306)"; short_name="TOPIX(1306)"; symbol="1306.T";
        tv_symbol="NATIVE:TOPIX"; decimals=1; prefix=""; suffix="円"; category="JP"; is_primary=$true;
        fallbacks=@(
            @{ symbol="1305.T"; name="TOPIX (連動ETF 1305)"; short_name="TOPIX(1305)" },
            @{ symbol="1475.T"; name="TOPIX (連動ETF 1475)"; short_name="TOPIX(1475)" }
        )
    },
    @{ id="nikkei"; name="日経平均";       short_name="日経225"; symbol="^N225"; tv_symbol="FOREXCOM:JP225";  decimals=2; prefix="";  suffix="";   category="JP"; is_primary=$false; fallbacks=@() },
    @{ id="sp500";  name="S&P 500";        short_name="S&P500";  symbol="^GSPC"; tv_symbol="FOREXCOM:SPXUSD"; decimals=2; prefix="";  suffix="";   category="US"; is_primary=$false; fallbacks=@() },
    @{ id="nasdaq"; name="NASDAQ";         short_name="NASDAQ";  symbol="^IXIC"; tv_symbol="FOREXCOM:NSXUSD"; decimals=2; prefix="";  suffix="";   category="US"; is_primary=$false; fallbacks=@() },
    @{ id="sox";    name="SOX半導体";      short_name="SOX";     symbol="^SOX";  tv_symbol="NASDAQ:SOXX";     decimals=2; prefix="";  suffix="";   category="US"; is_primary=$false; fallbacks=@() },
    @{ id="usdjpy"; name="ドル円";         short_name="USD/JPY"; symbol="JPY=X"; tv_symbol="FX:USDJPY";       decimals=2; prefix="";  suffix="円"; category="FX"; is_primary=$false; fallbacks=@() },
    @{ id="us10y";  name="米10年債利回り"; short_name="米10Y";   symbol="^TNX";  tv_symbol="FRED:DGS10";      decimals=3; prefix="";  suffix="%";  category="BOND"; is_primary=$false; fallbacks=@() },
    @{ id="gold";   name="金 (Gold)";      short_name="金";      symbol="GC=F";  tv_symbol="TVC:GOLD";        decimals=1; prefix="$"; suffix="";   category="CMD"; is_primary=$false; fallbacks=@() },
    @{ id="crude";  name="WTI原油";        short_name="原油";    symbol="CL=F";  tv_symbol="TVC:USOIL";       decimals=2; prefix="$"; suffix="";   category="CMD"; is_primary=$false; fallbacks=@() },
    @{ id="vix";    name="VIX指数";        short_name="VIX";     symbol="^VIX";  tv_symbol="CAPITALCOM:VIX";  decimals=2; prefix="";  suffix="";   category="VOL"; is_primary=$false; fallbacks=@() }
)

$JpStocksConfig = @(
    # 半導体・電機 (6)
    @{ code="8035"; symbol="8035.T"; name="東京エレクトロン";     short="東エレク";   sector="半導体・電機";       weight=2.4 },
    @{ code="6857"; symbol="6857.T"; name="アドバンテスト";       short="アドバン";   sector="半導体・電機";       weight=2.0 },
    @{ code="6861"; symbol="6861.T"; name="キーエンス";           short="キーエンス"; sector="半導体・電機";       weight=2.0 },
    @{ code="6758"; symbol="6758.T"; name="ソニーG";              short="ソニーG";    sector="半導体・電機";       weight=2.6 },
    @{ code="6501"; symbol="6501.T"; name="日立製作所";           short="日立";       sector="半導体・電機";       weight=2.2 },
    @{ code="7741"; symbol="7741.T"; name="HOYA";                 short="HOYA";       sector="半導体・電機";       weight=1.4 },
    # 重工・製造・自動車 (6)
    @{ code="7203"; symbol="7203.T"; name="トヨタ自動車";         short="トヨタ";     sector="重工・製造・自動車"; weight=3.4 },
    @{ code="7011"; symbol="7011.T"; name="三菱重工業";           short="三菱重工";   sector="重工・製造・自動車"; weight=1.7 },
    @{ code="6503"; symbol="6503.T"; name="三菱電機";             short="三菱電機";   sector="重工・製造・自動車"; weight=1.5 },
    @{ code="6981"; symbol="6981.T"; name="村田製作所";           short="村田製";     sector="重工・製造・自動車"; weight=1.3 },
    @{ code="6752"; symbol="6752.T"; name="パナソニックHD";       short="パナHD";     sector="重工・製造・自動車"; weight=1.3 },
    @{ code="5803"; symbol="5803.T"; name="フジクラ";             short="フジクラ";   sector="重工・製造・自動車"; weight=1.2 },
    # 金融 (4)
    @{ code="8306"; symbol="8306.T"; name="三菱UFJ";              short="三菱UFJ";    sector="金融";               weight=2.6 },
    @{ code="8316"; symbol="8316.T"; name="三井住友FG";           short="三井住友";   sector="金融";               weight=1.9 },
    @{ code="8411"; symbol="8411.T"; name="みずほFG";             short="みずほFG";   sector="金融";               weight=1.6 },
    @{ code="8766"; symbol="8766.T"; name="東京海上HD";           short="東京海上";   sector="金融";               weight=1.6 },
    # 情報・通信・エンタメ (5)
    @{ code="9984"; symbol="9984.T"; name="ソフトバンクG";        short="SBG";        sector="情報・通信・エンタメ"; weight=2.1 },
    @{ code="9432"; symbol="9432.T"; name="NTT";                  short="NTT";        sector="情報・通信・エンタメ"; weight=1.8 },
    @{ code="9433"; symbol="9433.T"; name="KDDI";                 short="KDDI";       sector="情報・通信・エンタメ"; weight=1.7 },
    @{ code="9434"; symbol="9434.T"; name="ソフトバンク";         short="SB";         sector="情報・通信・エンタメ"; weight=1.3 },
    @{ code="7974"; symbol="7974.T"; name="任天堂";               short="任天堂";     sector="情報・通信・エンタメ"; weight=1.7 },
    # 商社・小売・サービス (6)
    @{ code="8058"; symbol="8058.T"; name="三菱商事";             short="三菱商事";   sector="商社・小売・サービス"; weight=1.9 },
    @{ code="8001"; symbol="8001.T"; name="伊藤忠商事";           short="伊藤忠";     sector="商社・小売・サービス"; weight=1.7 },
    @{ code="8031"; symbol="8031.T"; name="三井物産";             short="三井物産";   sector="商社・小売・サービス"; weight=1.7 },
    @{ code="8053"; symbol="8053.T"; name="住友商事";             short="住友商事";   sector="商社・小売・サービス"; weight=1.3 },
    @{ code="9983"; symbol="9983.T"; name="ファーストリテイリング"; short="ファストリ"; sector="商社・小売・サービス"; weight=2.2 },
    @{ code="6098"; symbol="6098.T"; name="リクルートHD";         short="リクルート"; sector="商社・小売・サービス"; weight=2.0 },
    # 素材・医薬・食品 (3)
    @{ code="4063"; symbol="4063.T"; name="信越化学";             short="信越化学";   sector="素材・医薬・食品";   weight=1.8 },
    @{ code="4502"; symbol="4502.T"; name="武田薬品";             short="武田薬品";   sector="素材・医薬・食品";   weight=1.4 },
    @{ code="2914"; symbol="2914.T"; name="JT";                   short="JT";         sector="素材・医薬・食品";   weight=1.5 }
)

$Topix17Config = @(
    @{ code="1617"; symbol="1617.T"; name="食品";               short="食品" },
    @{ code="1618"; symbol="1618.T"; name="エネルギー資源";     short="エネルギー" },
    @{ code="1619"; symbol="1619.T"; name="建設・資材";         short="建設・資材" },
    @{ code="1620"; symbol="1620.T"; name="素材・化学";         short="素材・化学" },
    @{ code="1621"; symbol="1621.T"; name="医薬品";             short="医薬品" },
    @{ code="1622"; symbol="1622.T"; name="自動車・輸送機";     short="自動車・輸送" },
    @{ code="1623"; symbol="1623.T"; name="鉄鋼・非鉄";         short="鉄鋼・非鉄" },
    @{ code="1624"; symbol="1624.T"; name="機械";               short="機械" },
    @{ code="1625"; symbol="1625.T"; name="電機・精密";         short="電機・精密" },
    @{ code="1626"; symbol="1626.T"; name="情報通信・サービス"; short="情報通信" },
    @{ code="1627"; symbol="1627.T"; name="電力・ガス";         short="電力・ガス" },
    @{ code="1628"; symbol="1628.T"; name="運輸・物流";         short="運輸・物流" },
    @{ code="1629"; symbol="1629.T"; name="商社・卸売";         short="商社・卸売" },
    @{ code="1630"; symbol="1630.T"; name="小売";               short="小売" },
    @{ code="1631"; symbol="1631.T"; name="銀行";               short="銀行" },
    @{ code="1632"; symbol="1632.T"; name="金融(除銀行)";       short="金融(除銀)" },
    @{ code="1633"; symbol="1633.T"; name="不動産";             short="不動産" }
)

$FeedsConfig = @(
    @{
        url="https://news.google.com/rss/search?q=site:finance.yahoo.co.jp+OR+%E6%97%A5%E7%B5%8C%E5%B9%B3%E5%9D%87+OR+%E6%A0%AA%E4%BE%A1&hl=ja&gl=JP&ceid=JP:ja"
        source="Yahoo!ファイナンス"; source_key="yahoo_jp"; category="markets"; strip_google=$true; auto_classify=$false
    },
    @{
        url="https://assets.wor.jp/rss/rdf/nikkei/news.rdf"
        source="日経新聞"; source_key="nikkei"; category="economy"; strip_google=$false; auto_classify=$true
    },
    @{
        url="https://search.cnbc.com/rs/search/combinedcms/view.xml?partnerId=wrss01&id=10000664"
        source="CNBC Markets"; source_key="cnbc"; category="markets"; strip_google=$false; auto_classify=$false
    },
    @{
        url="https://feeds.finance.yahoo.com/rss/2.0/headline?s=%5EGSPC&region=US&lang=en-US"
        source="Yahoo! Finance"; source_key="yahoo_us"; category="markets"; strip_google=$false; auto_classify=$false
    },
    @{
        url="https://www3.nhk.or.jp/rss/news/cat5.xml"
        source="NHK経済"; source_key="nhk_econ"; category="economy"; strip_google=$false; auto_classify=$false
    },
    @{
        url="https://news.yahoo.co.jp/rss/categories/business.xml"
        source="Yahoo!経済"; source_key="yahoo_econ"; category="economy"; strip_google=$false; auto_classify=$false
    },
    @{
        url="https://news.google.com/rss/search?q=site:jp.reuters.com&hl=ja&gl=JP&ceid=JP:ja"
        source="ロイター"; source_key="reuters"; category="economy"; strip_google=$true; auto_classify=$true
    },
    @{
        url="https://search.cnbc.com/rs/search/combinedcms/view.xml?partnerId=wrss01&id=20910258"
        source="CNBC Economy"; source_key="cnbc"; category="economy"; strip_google=$false; auto_classify=$false
    },
    @{
        url="https://www3.nhk.or.jp/rss/news/cat4.xml"
        source="NHK政治"; source_key="nhk_pol"; category="politics"; strip_google=$false; auto_classify=$false
    },
    @{
        url="https://www3.nhk.or.jp/rss/news/cat6.xml"
        source="NHK国際"; source_key="nhk_world"; category="politics"; strip_google=$false; auto_classify=$false
    },
    @{
        url="https://news.yahoo.co.jp/rss/topics/world.xml"
        source="Yahoo!国際"; source_key="yahoo_world"; category="politics"; strip_google=$false; auto_classify=$false
    }
)

$MarketKeywords = @(
    "日経","株価","株式","東証","TOPIX","S&P","ナスダック","ダウ","SOX",
    "半導体","相場","NY株","米株","日本株","決算","上場","IPO","配当",
    "自社株","為替","ドル円","円安","円高","先物","原油","金相場","ビットコイン",
    "国債","利回り","長期金利","エヌビディア","テスラ","アップル","投資"
)
$PoliticsKeywords = @(
    "大統領","首相","トランプ","政府","国会","法案","選挙","外交","首脳",
    "与党","野党","自民","維新","立憲","公明","党大会","派閥","安倍派",
    "内閣","大臣","制裁","ウクライナ","ロシア","中国","台湾",
    "中東","イスラエル","イラン","北朝鮮","EU","G7","G20","NATO","国連",
    "安全保障","防衛","条約","大使","関税","政権","政治"
)

function Get-Utf8TextFromUrl {
    param([string]$Url)
    $req = [System.Net.HttpWebRequest]::Create($Url)
    $req.UserAgent = $UserAgent
    $req.Accept = "application/json, application/xml, text/xml, application/rss+xml, */*"
    $req.Timeout = 15000
    $req.ReadWriteTimeout = 15000
    $req.AutomaticDecompression = [System.Net.DecompressionMethods]::GZip -bor [System.Net.DecompressionMethods]::Deflate
    $resp = $req.GetResponse()
    try {
        $stream = $resp.GetResponseStream()
        $reader = New-Object System.IO.StreamReader($stream, [System.Text.Encoding]::UTF8, $true)
        try {
            return $reader.ReadToEnd()
        } finally {
            $reader.Dispose()
        }
    } finally {
        $resp.Dispose()
    }
}

function Get-YahooChartResult {
    param([string]$Symbol, [string]$Query)
    $enc = [Uri]::EscapeDataString($Symbol)
    $lastErr = $null
    foreach ($yh in $YahooHosts) {
        try {
            $jsonText = Get-Utf8TextFromUrl "https://${yh}/v8/finance/chart/${enc}?${Query}"
            $obj = $jsonText | ConvertFrom-Json
            if ($null -ne $obj.chart -and $null -ne $obj.chart.result -and $obj.chart.result.Count -gt 0) {
                return $obj.chart.result[0]
            }
            throw "Empty chart result for $Symbol"
        } catch {
            $lastErr = $_
            Start-Sleep -Milliseconds 150
        }
    }
    throw $lastErr
}

function Clean-Text {
    param([string]$Raw)
    if ([string]::IsNullOrWhiteSpace($Raw)) { return "" }
    $decoded = [System.Net.WebUtility]::HtmlDecode($Raw)
    $stripped = [regex]::Replace($decoded, "<[^>]+>", " ")
    $normalized = [regex]::Replace($stripped, "\s+", " ").Trim()
    return $normalized
}

function Clean-GoogleTitle {
    param([string]$Title)
    $parts = [regex]::Split($Title, "\s+-\s+")
    if ($parts.Length -ge 2) {
        $tail = $parts[$parts.Length - 1].Trim()
        $known = @("ロイター","Reuters","Yahoo!","ファイナンス","日本経済新聞","日経","ブルームバーグ","Bloomberg","みんかぶ","株探","NHK","共同通信","時事","東洋経済","ダイヤモンド","CNN","BBC")
        foreach ($k in $known) {
            if ($tail.Contains($k)) {
                return (($parts[0..($parts.Length - 2)]) -join " - ").Trim()
            }
        }
    }
    return $Title.Trim()
}

function Get-ReutersCategory {
    param([string]$Title, [string]$Summary)
    $blob = "$Title $Summary"
    $ms = 0
    $ps = 0
    foreach ($kw in $MarketKeywords) { if ($blob.Contains($kw)) { $ms++ } }
    foreach ($kw in $PoliticsKeywords) { if ($blob.Contains($kw)) { $ps++ } }
    if ($ms -gt $ps -and $ms -ge 1) { return "markets" }
    if ($ps -gt $ms -and $ps -ge 1) { return "politics" }
    return "economy"
}

function Get-Sha1Short {
    param([string]$Text)
    $sha1 = [System.Security.Cryptography.SHA1]::Create()
    try {
        $bytes = [System.Text.Encoding]::UTF8.GetBytes($Text)
        $hash = $sha1.ComputeHash($bytes)
        return ([BitConverter]::ToString($hash).Replace("-", "").ToLower()).Substring(0, 12)
    } finally {
        $sha1.Dispose()
    }
}

function Parse-DateToJst {
    param([string]$Raw)
    if ([string]::IsNullOrWhiteSpace($Raw)) { return $null }
    $dto = [DateTimeOffset]::MinValue
    if ([DateTimeOffset]::TryParse($Raw.Trim(), [System.Globalization.CultureInfo]::InvariantCulture, [System.Globalization.DateTimeStyles]::AssumeUniversal, [ref]$dto)) {
        return $dto.ToOffset($JstOffset)
    }
    return $null
}

function Get-Downsampled {
    param([double[]]$Values, [int]$MaxPoints, [int]$Decimals)
    $clean = New-Object System.Collections.Generic.List[double]
    foreach ($v in $Values) {
        $clean.Add([Math]::Round($v, $Decimals))
    }
    $count = $clean.Count
    if ($count -le $MaxPoints) {
        return $clean.ToArray()
    }
    $out = New-Object System.Collections.Generic.List[double]
    $step = ($count - 1) / [double]($MaxPoints - 1)
    for ($i = 0; $i -lt $MaxPoints; $i++) {
        $idx = [int][Math]::Round($i * $step)
        if ($idx -ge $count) { $idx = $count - 1 }
        $out.Add($clean[$idx])
    }
    return $out.ToArray()
}

function Normalize-TitleKey {
    param([string]$Title)
    $k = [regex]::Replace($Title.ToLowerInvariant(), "[\s\p{P}\p{S}_]+", "")
    if ($k.Length -gt 60) { return $k.Substring(0, 60) }
    return $k
}

function Get-PropValue {
    param($Obj, [string]$Name)
    if ($null -eq $Obj) { return $null }
    if ($Obj -is [System.Collections.IDictionary]) {
        if ($Obj.Contains($Name)) { return $Obj[$Name] }
        return $null
    }
    $prop = $Obj.PSObject.Properties[$Name]
    if ($null -ne $prop) { return $prop.Value }
    return $null
}

function Get-QuoteUrl {
    param([string]$Symbol, [string]$Market)
    if ($Symbol.ToUpperInvariant().EndsWith(".T") -or $Market.ToUpperInvariant() -eq "JP") {
        return "https://finance.yahoo.co.jp/quote/$Symbol"
    }
    return "https://finance.yahoo.com/quote/$([Uri]::EscapeDataString($Symbol))"
}

function Read-PreviousAiSummary {
    if (-not (Test-Path -LiteralPath $OutPath)) { return $null }
    try {
        $txt = [System.IO.File]::ReadAllText($OutPath, [System.Text.Encoding]::UTF8)
        $m = [regex]::Match($txt, "window\.MARKET_DATA\s*=\s*(\{[\s\S]*\})\s*;?\s*$")
        if (-not $m.Success) { return $null }
        $prev = $m.Groups[1].Value | ConvertFrom-Json
        return (Get-PropValue $prev "aiSummary")
    } catch {
        return $null
    }
}

Write-Host "=== Market Data Update (PowerShell Fallback) ($($NowJst.ToString('yyyy-MM-dd HH:mm:ss')) JST) ===" -ForegroundColor Cyan

$IndicesList = New-Object System.Collections.Generic.List[object]
$ErrorsList = New-Object System.Collections.Generic.List[string]
$PrevAiSummary = Read-PreviousAiSummary

Write-Host "`n[1/6] Fetching market indices..."
foreach ($cfg in $IndicesConfig) {
    $candidates = @(@{ symbol=$cfg.symbol; name=$cfg.name; short_name=$cfg.short_name })
    foreach ($fb in $cfg.fallbacks) { $candidates += $fb }

    $fetched = $null
    $lastMsg = ""
    foreach ($cand in $candidates) {
        $sym = $cand.symbol
        $decimals = [int]$cfg.decimals
        try {
            $res1d = Get-YahooChartResult -Symbol $sym -Query "range=1d&interval=5m"
            $meta = $res1d.meta

            $priceObj = Get-PropValue $meta "regularMarketPrice"
            $prevObj = Get-PropValue $meta "previousClose"
            if ($null -eq $prevObj) { $prevObj = Get-PropValue $meta "chartPreviousClose" }

            $sparkRaw = New-Object System.Collections.Generic.List[double]
            $quoteArr = @(Get-PropValue (Get-PropValue $res1d "indicators") "quote")
            if ($quoteArr.Count -gt 0 -and $null -ne $quoteArr[0]) {
                $closeArr = Get-PropValue $quoteArr[0] "close"
                if ($null -ne $closeArr) {
                    foreach ($c in @($closeArr)) {
                        if ($null -ne $c) { $sparkRaw.Add([double]$c) }
                    }
                }
            }

            if ($sparkRaw.Count -lt 3 -or $null -eq $prevObj -or $null -eq $priceObj) {
                $res5d = Get-YahooChartResult -Symbol $sym -Query "range=5d&interval=1d"
                $meta5d = $res5d.meta
                if ($null -eq $priceObj) { $priceObj = Get-PropValue $meta5d "regularMarketPrice" }

                $dailyCloses = New-Object System.Collections.Generic.List[double]
                $q5 = @(Get-PropValue (Get-PropValue $res5d "indicators") "quote")
                if ($q5.Count -gt 0 -and $null -ne $q5[0]) {
                    $cl5 = Get-PropValue $q5[0] "close"
                    if ($null -ne $cl5) {
                        foreach ($c in @($cl5)) {
                            if ($null -ne $c) { $dailyCloses.Add([double]$c) }
                        }
                    }
                }
                if ($sparkRaw.Count -lt 3 -and $dailyCloses.Count -gt 0) {
                    $sparkRaw = $dailyCloses
                }
                if ($null -eq $prevObj -and $dailyCloses.Count -ge 2) {
                    $prevObj = $dailyCloses[$dailyCloses.Count - 2]
                } elseif ($null -eq $prevObj -and $dailyCloses.Count -ge 1) {
                    $prevObj = $dailyCloses[$dailyCloses.Count - 1]
                }
            }

            if ($null -eq $priceObj) { throw "Missing price for $sym" }
            $price = [double]$priceObj
            $prevClose = if ($null -ne $prevObj) { [double]$prevObj } else { $price }

            if ($sparkRaw.Count -gt 0) {
                if ([Math]::Abs($sparkRaw[$sparkRaw.Count - 1] - $price) -gt 1e-6) {
                    $sparkRaw.Add($price)
                }
            } else {
                $sparkRaw.Add($prevClose)
                $sparkRaw.Add($price)
            }

            $change = $price - $prevClose
            $changePct = if ($prevClose -ne 0) { ($change / $prevClose) * 100.0 } else { 0.0 }
            $mktTs = Get-PropValue $meta "regularMarketTime"
            $marketTime = ""
            if ($null -ne $mktTs) {
                $marketTime = [DateTimeOffset]::FromUnixTimeSeconds([int64]$mktTs).ToOffset($JstOffset).ToString("MM/dd HH:mm")
            }

            $sparkDecimals = if ($decimals -gt 2) { $decimals } else { 2 }
            $sparkline = @(Get-Downsampled -Values $sparkRaw.ToArray() -MaxPoints $MaxSparklinePoints -Decimals $sparkDecimals)

            $fetched = [ordered]@{
                id          = $cfg.id
                name        = $cand.name
                short_name  = $cand.short_name
                symbol      = $sym
                tv_symbol   = $cfg.tv_symbol
                price       = [Math]::Round($price, $decimals)
                prev_close  = [Math]::Round($prevClose, $decimals)
                change      = [Math]::Round($change, $decimals)
                change_pct  = [Math]::Round($changePct, 2)
                decimals    = $decimals
                prefix      = $cfg.prefix
                suffix      = $cfg.suffix
                category    = $cfg.category
                sparkline   = $sparkline
                market_time = $marketTime
            }
            if ($cfg.is_primary) {
                $fetched["is_primary"] = $true
            }
            break
        } catch {
            $lastMsg = $_.Exception.Message
        }
    }

    if ($null -ne $fetched) {
        $IndicesList.Add($fetched)
        $sign = if ($fetched.change -ge 0) { "+" } else { "" }
        Write-Host ("  [OK] {0} ({1}): {2} ({3}{4}%)" -f $fetched.name, $fetched.symbol, $fetched.price, $sign, $fetched.change_pct) -ForegroundColor Green
    } else {
        $msg = "Index $($cfg.symbol): $lastMsg"
        $ErrorsList.Add($msg)
        Write-Host "  [ERR] $msg" -ForegroundColor Red
    }
}

Write-Host "`n[2/6] Fetching TOPIX chart time series..."
$TopixItem = $null
foreach ($ix in $IndicesList) {
    if ($ix.id -eq "topix") { $TopixItem = $ix; break }
}
$TopixSym = if ($null -ne $TopixItem) { $TopixItem.symbol } else { "1306.T" }
$TopixName = if ($null -ne $TopixItem) { $TopixItem.name } else { "TOPIX (連動ETF 1306)" }
$TopixPrice = if ($null -ne $TopixItem) { $TopixItem.price } else { $null }
$TopixPrev = if ($null -ne $TopixItem) { $TopixItem.prev_close } else { $null }
$TopixChg = if ($null -ne $TopixItem) { $TopixItem.change } else { $null }
$TopixPct = if ($null -ne $TopixItem) { $TopixItem.change_pct } else { $null }

$TopixRanges = [ordered]@{}
$RangeSpecs = @(
    @{ key="1d"; query="range=1d&interval=5m"; fmt="HH:mm" },
    @{ key="1m"; query="range=1mo&interval=1d"; fmt="MM/dd" },
    @{ key="3m"; query="range=3mo&interval=1d"; fmt="MM/dd" },
    @{ key="1y"; query="range=1y&interval=1d"; fmt="yy/MM/dd" }
)
foreach ($rs in $RangeSpecs) {
    $pts = New-Object System.Collections.Generic.List[object]
    try {
        $res = Get-YahooChartResult -Symbol $TopixSym -Query $rs.query
        $meta = $res.meta
        if ($null -eq $TopixPrev) {
            $pv = Get-PropValue $meta "previousClose"
            if ($null -eq $pv) { $pv = Get-PropValue $meta "chartPreviousClose" }
            if ($null -ne $pv) { $TopixPrev = [Math]::Round([double]$pv, 1) }
        }
        $tsArr = @(Get-PropValue $res "timestamp")
        $qArr = @(Get-PropValue (Get-PropValue $res "indicators") "quote")
        if ($qArr.Count -gt 0 -and $null -ne $qArr[0]) {
            $oArr = @(Get-PropValue $qArr[0] "open")
            $hArr = @(Get-PropValue $qArr[0] "high")
            $lArr = @(Get-PropValue $qArr[0] "low")
            $cArr = @(Get-PropValue $qArr[0] "close")
            for ($i = 0; $i -lt $tsArr.Count; $i++) {
                if ($null -eq $tsArr[$i]) { continue }
                if ($i -ge $cArr.Count -or $null -eq $cArr[$i]) { continue }
                $c = [double]$cArr[$i]
                $o = if ($i -lt $oArr.Count -and $null -ne $oArr[$i]) { [double]$oArr[$i] } else { $c }
                $h = if ($i -lt $hArr.Count -and $null -ne $hArr[$i]) { [double]$hArr[$i] } else { [Math]::Max($o, $c) }
                $l = if ($i -lt $lArr.Count -and $null -ne $lArr[$i]) { [double]$lArr[$i] } else { [Math]::Min($o, $c) }
                $lbl = [DateTimeOffset]::FromUnixTimeSeconds([int64]$tsArr[$i]).ToOffset($JstOffset).ToString($rs.fmt)
                $pts.Add(@($lbl, [Math]::Round($o, 1), [Math]::Round($h, 1), [Math]::Round($l, 1), [Math]::Round($c, 1)))
            }
        }
        Write-Host ("  [OK] TOPIX chart {0} [{1}]: {2} pts" -f $TopixSym, $rs.key, $pts.Count) -ForegroundColor Green
    } catch {
        $ErrorsList.Add("TOPIX chart ${TopixSym} [$($rs.key)]: $($_.Exception.Message)")
        Write-Host ("  [ERR] TOPIX chart {0} [{1}]: {2}" -f $TopixSym, $rs.key, $_.Exception.Message) -ForegroundColor Red
    }
    $TopixRanges[$rs.key] = @($pts.ToArray())
}

$TopixChart = [ordered]@{
    symbol     = $TopixSym
    name       = $TopixName
    currency   = "JPY"
    price      = $TopixPrice
    prev_close = $TopixPrev
    change     = $TopixChg
    change_pct = $TopixPct
    ranges     = $TopixRanges
    url        = (Get-QuoteUrl -Symbol $TopixSym -Market "JP")
}

Write-Host "`n[3/6] Fetching TOPIX Core30 & TOPIX-17 ETFs..."
$JpStocksList = New-Object System.Collections.Generic.List[object]
foreach ($scfg in $JpStocksConfig) {
    $sym = $scfg.symbol
    try {
        $res = Get-YahooChartResult -Symbol $sym -Query "range=1d&interval=1d"
        $meta = $res.meta
        $pObj = Get-PropValue $meta "regularMarketPrice"
        $pvObj = Get-PropValue $meta "previousClose"
        if ($null -eq $pvObj) { $pvObj = Get-PropValue $meta "chartPreviousClose" }
        if ($null -eq $pObj) { throw "Missing price" }
        $pVal = [double]$pObj
        $pvVal = if ($null -ne $pvObj) { [double]$pvObj } else { $pVal }
        $chg = $pVal - $pvVal
        $pct = if ($pvVal -ne 0) { ($chg / $pvVal) * 100.0 } else { 0.0 }
        $JpStocksList.Add([ordered]@{
            code       = $scfg.code
            symbol     = $sym
            name       = $scfg.name
            short      = $scfg.short
            sector     = $scfg.sector
            weight     = $scfg.weight
            price      = [Math]::Round($pVal, 1)
            prev_close = [Math]::Round($pvVal, 1)
            change     = [Math]::Round($chg, 1)
            change_pct = [Math]::Round($pct, 2)
            url        = "https://finance.yahoo.co.jp/quote/$sym"
        })
    } catch {
        $ErrorsList.Add("JP Stock ${sym}: $($_.Exception.Message)")
    }
}
Write-Host ("  [OK] TOPIX Core30 Stocks: {0}/{1}" -f $JpStocksList.Count, $JpStocksConfig.Count) -ForegroundColor Green

$Topix17List = New-Object System.Collections.Generic.List[object]
foreach ($tcfg in $Topix17Config) {
    $sym = $tcfg.symbol
    try {
        $res = Get-YahooChartResult -Symbol $sym -Query "range=1d&interval=1d"
        $meta = $res.meta
        $pObj = Get-PropValue $meta "regularMarketPrice"
        $pvObj = Get-PropValue $meta "previousClose"
        if ($null -eq $pvObj) { $pvObj = Get-PropValue $meta "chartPreviousClose" }
        if ($null -eq $pObj) { throw "Missing price" }
        $pVal = [double]$pObj
        $pvVal = if ($null -ne $pvObj) { [double]$pvObj } else { $pVal }
        $chg = $pVal - $pvVal
        $pct = if ($pvVal -ne 0) { ($chg / $pvVal) * 100.0 } else { 0.0 }
        $Topix17List.Add([ordered]@{
            code       = $tcfg.code
            symbol     = $sym
            name       = $tcfg.name
            short      = $tcfg.short
            price      = [Math]::Round($pVal, 1)
            prev_close = [Math]::Round($pvVal, 1)
            change     = [Math]::Round($chg, 1)
            change_pct = [Math]::Round($pct, 2)
            url        = "https://finance.yahoo.co.jp/quote/$sym"
        })
    } catch {
        $ErrorsList.Add("TOPIX-17 ${sym}: $($_.Exception.Message)")
    }
}
Write-Host ("  [OK] TOPIX-17 Sector ETFs: {0}/{1}" -f $Topix17List.Count, $Topix17Config.Count) -ForegroundColor Green

Write-Host "`n[4/6] Fetching watchlist quotes..."
$WatchlistOut = New-Object System.Collections.Generic.List[object]
if (Test-Path -LiteralPath $WatchlistPath) {
    try {
        $wlRawText = [System.IO.File]::ReadAllText($WatchlistPath, [System.Text.Encoding]::UTF8)
        $wlRawText = $wlRawText.TrimStart([char]0xFEFF)
        $wlParsed = $wlRawText | ConvertFrom-Json
        $wlItems = New-Object System.Collections.Generic.List[object]
        foreach ($wx in $wlParsed) {
            if ($null -ne $wx) { $wlItems.Add($wx) }
        }
        foreach ($w in $wlItems) {
            $sym = [string](Get-PropValue $w "symbol")
            if ([string]::IsNullOrWhiteSpace($sym)) { continue }
            $sym = $sym.Trim()
            $wName = [string](Get-PropValue $w "name")
            if ([string]::IsNullOrWhiteSpace($wName)) { $wName = $sym }
            $wMarket = [string](Get-PropValue $w "market")
            if ([string]::IsNullOrWhiteSpace($wMarket)) {
                $wMarket = if ($sym.ToUpperInvariant().EndsWith(".T")) { "JP" } else { "US" }
            }
            $wMarket = $wMarket.Trim().ToUpperInvariant()
            $wNote = [string](Get-PropValue $w "note")

            try {
                $res1d = Get-YahooChartResult -Symbol $sym -Query "range=1d&interval=5m"
                $meta = $res1d.meta
                $pObj = Get-PropValue $meta "regularMarketPrice"
                $pvObj = Get-PropValue $meta "previousClose"
                if ($null -eq $pvObj) { $pvObj = Get-PropValue $meta "chartPreviousClose" }
                $curr = [string](Get-PropValue $meta "currency")
                if ([string]::IsNullOrWhiteSpace($curr)) { $curr = if ($wMarket -eq "JP") { "JPY" } else { "USD" } }
                $curr = $curr.ToUpperInvariant()

                $sparkRaw = New-Object System.Collections.Generic.List[double]
                $qArr = @(Get-PropValue (Get-PropValue $res1d "indicators") "quote")
                if ($qArr.Count -gt 0 -and $null -ne $qArr[0]) {
                    $cArr = Get-PropValue $qArr[0] "close"
                    if ($null -ne $cArr) {
                        foreach ($c in @($cArr)) { if ($null -ne $c) { $sparkRaw.Add([double]$c) } }
                    }
                }

                if ($sparkRaw.Count -lt 3 -or $null -eq $pObj -or $null -eq $pvObj) {
                    $res5d = Get-YahooChartResult -Symbol $sym -Query "range=5d&interval=1d"
                    $meta5d = $res5d.meta
                    if ($null -eq $pObj) { $pObj = Get-PropValue $meta5d "regularMarketPrice" }
                    $daily = New-Object System.Collections.Generic.List[double]
                    $q5 = @(Get-PropValue (Get-PropValue $res5d "indicators") "quote")
                    if ($q5.Count -gt 0 -and $null -ne $q5[0]) {
                        $cl5 = Get-PropValue $q5[0] "close"
                        if ($null -ne $cl5) {
                            foreach ($c in @($cl5)) { if ($null -ne $c) { $daily.Add([double]$c) } }
                        }
                    }
                    if ($sparkRaw.Count -lt 3 -and $daily.Count -gt 0) { $sparkRaw = $daily }
                    if ($null -eq $pvObj -and $daily.Count -ge 2) { $pvObj = $daily[$daily.Count - 2] }
                    elseif ($null -eq $pvObj -and $daily.Count -ge 1) { $pvObj = $daily[$daily.Count - 1] }
                }

                if ($null -eq $pObj) { throw "Missing price" }
                $pVal = [double]$pObj
                $pvVal = if ($null -ne $pvObj) { [double]$pvObj } else { $pVal }
                if ($sparkRaw.Count -gt 0) {
                    if ([Math]::Abs($sparkRaw[$sparkRaw.Count - 1] - $pVal) -gt 1e-6) { $sparkRaw.Add($pVal) }
                } else {
                    $sparkRaw.Add($pvVal)
                    $sparkRaw.Add($pVal)
                }
                $chg = $pVal - $pvVal
                $pct = if ($pvVal -ne 0) { ($chg / $pvVal) * 100.0 } else { 0.0 }
                $dec = if ($curr -eq "JPY") { 1 } else { 2 }
                $sDec = if ($dec -gt 2) { $dec } else { 2 }
                $mktTs = Get-PropValue $meta "regularMarketTime"
                $mktTime = if ($null -ne $mktTs) { [DateTimeOffset]::FromUnixTimeSeconds([int64]$mktTs).ToOffset($JstOffset).ToString("MM/dd HH:mm") } else { "" }

                $WatchlistOut.Add([ordered]@{
                    symbol      = $sym
                    name        = $wName.Trim()
                    market      = $wMarket
                    note        = if ($null -ne $wNote) { $wNote.Trim() } else { "" }
                    currency    = $curr
                    decimals    = $dec
                    price       = [Math]::Round($pVal, $dec)
                    prev_close  = [Math]::Round($pvVal, $dec)
                    change      = [Math]::Round($chg, $dec)
                    change_pct  = [Math]::Round($pct, 2)
                    sparkline   = @(Get-Downsampled -Values $sparkRaw.ToArray() -MaxPoints $MaxSparklinePoints -Decimals $sDec)
                    market_time = $mktTime
                    url         = (Get-QuoteUrl -Symbol $sym -Market $wMarket)
                })
            } catch {
                $ErrorsList.Add("Watchlist ${sym}: $($_.Exception.Message)")
            }
        }
        Write-Host ("  [OK] Watchlist: {0}/{1}" -f $WatchlistOut.Count, $wlItems.Count) -ForegroundColor Green
    } catch {
        $ErrorsList.Add("Watchlist config error: $($_.Exception.Message)")
        Write-Host "  [ERR] Watchlist config error: $($_.Exception.Message)" -ForegroundColor Red
    }
} else {
    Write-Host "  [WARN] watchlist.json not found — skipping watchlist." -ForegroundColor Yellow
}

Write-Host "`n[5/6] Fetching RSS news feeds..."
$NewsList = New-Object System.Collections.Generic.List[object]
$SeenTitles = New-Object 'System.Collections.Generic.HashSet[string]'
$SeenLinks = New-Object 'System.Collections.Generic.HashSet[string]'

foreach ($fcfg in $FeedsConfig) {
    $source = $fcfg.source
    try {
        $xmlText = Get-Utf8TextFromUrl $fcfg.url
        $xmlText = $xmlText.TrimStart([char]0xFEFF)
        $xmlText = [regex]::Replace($xmlText, "[\x00-\x08\x0B\x0C\x0E-\x1F]", "")

        $xmlDoc = New-Object System.Xml.XmlDocument
        $xmlDoc.XmlResolver = $null
        $xmlDoc.LoadXml($xmlText)

        $nodes = $xmlDoc.SelectNodes("//*[local-name()='item' or local-name()='entry']")
        $added = 0
        if ($nodes) {
            foreach ($node in $nodes) {
                if ($added -ge $MaxItemsPerFeed) { break }
                $rawTitle = ""
                $rawLink = ""
                $rawDate = ""
                $rawSummary = ""

                foreach ($child in $node.ChildNodes) {
                    if ($child.NodeType -ne [System.Xml.XmlNodeType]::Element) { continue }
                    $lname = $child.LocalName.ToLowerInvariant()
                    $ctext = $child.InnerText.Trim()
                    if ($lname -eq "title" -and -not $rawTitle) {
                        $rawTitle = $ctext
                    } elseif ($lname -eq "link" -and -not $rawLink) {
                        $href = $child.GetAttribute("href")
                        if (-not [string]::IsNullOrWhiteSpace($href)) {
                            $rawLink = $href.Trim()
                        } elseif (-not [string]::IsNullOrWhiteSpace($ctext)) {
                            $rawLink = $ctext
                        }
                    } elseif (($lname -eq "pubdate" -or $lname -eq "date" -or $lname -eq "updated" -or $lname -eq "published") -and -not $rawDate) {
                        $rawDate = $ctext
                    } elseif (($lname -eq "description" -or $lname -eq "summary" -or $lname -eq "encoded") -and -not $rawSummary) {
                        $rawSummary = $ctext
                    }
                }

                $title = Clean-Text $rawTitle
                if ($fcfg.strip_google) { $title = Clean-GoogleTitle $title }
                $link = $rawLink.Trim()
                if (-not $title -or -not $link) { continue }
                if (-not ($link.StartsWith("http://") -or $link.StartsWith("https://"))) { continue }

                $tkey = Normalize-TitleKey $title
                if ($SeenTitles.Contains($tkey) -or $SeenLinks.Contains($link)) { continue }
                [void]$SeenTitles.Add($tkey)
                [void]$SeenLinks.Add($link)

                $summary = Clean-Text $rawSummary
                if ($summary -eq $title -or ($fcfg.strip_google -and $summary.Length -gt 0 -and $summary.Contains($title) -and $summary.Length -lt ($title.Length + 40))) {
                    $summary = ""
                }
                if ($summary.Length -gt 180) {
                    $summary = $summary.Substring(0, 177).TrimEnd() + "..."
                }

                $pubDt = Parse-DateToJst $rawDate
                if ($null -eq $pubDt) { $pubDt = $NowJst }
                if ($pubDt -gt $NowJst.AddMinutes(10)) { $pubDt = $NowJst }

                $category = $fcfg.category
                if ($fcfg.auto_classify) {
                    $category = Get-ReutersCategory -Title $title -Summary $summary
                }

                $itemId = Get-Sha1Short "${source}:${link}"
                $newsItem = [ordered]@{
                    id                = $itemId
                    title             = $title
                    link              = $link
                    source            = $source
                    source_key        = $fcfg.source_key
                    category          = $category
                    published_iso     = $pubDt.ToString("yyyy-MM-ddTHH:mm:ss+09:00")
                    published_display = $pubDt.ToString("MM/dd HH:mm")
                    summary           = $summary
                }
                $NewsList.Add($newsItem)
                $added++
            }
        }
        Write-Host ("  [OK] {0}: {1} items" -f $source, $added) -ForegroundColor Green
    } catch {
        $msg = "Feed ${source}: $($_.Exception.Message)"
        $ErrorsList.Add($msg)
        Write-Host "  [ERR] $msg" -ForegroundColor Red
    }
}

$SortedNews = @($NewsList | Sort-Object -Property @{ Expression = { $_.published_iso }; Descending = $true })
if ($SortedNews.Count -gt $MaxTotalNews) {
    $SortedNews = @($SortedNews[0..($MaxTotalNews - 1)])
}

Write-Host "`n[6/6] AI news briefing status..."
$GeminiKey = [Environment]::GetEnvironmentVariable("GEMINI_API_KEY")
$GeminiModel = [Environment]::GetEnvironmentVariable("GEMINI_MODEL")
if ([string]::IsNullOrWhiteSpace($GeminiModel)) { $GeminiModel = $DefaultGeminiModel }

$AiSummary = $null
if ([string]::IsNullOrWhiteSpace($GeminiKey)) {
    Write-Host "  [SKIP] GEMINI_API_KEY is not set (status=no_key)." -ForegroundColor Yellow
    $AiSummary = [ordered]@{
        status     = "no_key"
        model      = $GeminiModel
        updated_at = ""
        overview   = ""
        top5       = @()
        message    = "APIキー未設定（設定後に毎時自動要約が表示されます）"
    }
} elseif ($null -ne $PrevAiSummary -and (Get-PropValue $PrevAiSummary "status") -eq "ok") {
    # PowerShell fallback keeps any existing Python-generated AI summary intact
    $AiSummary = $PrevAiSummary
    Write-Host "  [INFO] Preserved previous aiSummary (PowerShell fallback mode)."
} else {
    $AiSummary = [ordered]@{
        status     = "no_key"
        model      = $GeminiModel
        updated_at = ""
        overview   = ""
        top5       = @()
        message    = "APIキー未設定（設定後に毎時自動要約が表示されます）"
    }
}

$StopWatch.Stop()
$ElapsedSec = [Math]::Round($StopWatch.Elapsed.TotalSeconds, 2)

$CatMarkets = @($SortedNews | Where-Object { $_.category -eq "markets" }).Count
$CatEconomy = @($SortedNews | Where-Object { $_.category -eq "economy" }).Count
$CatPolitics = @($SortedNews | Where-Object { $_.category -eq "politics" }).Count

$Payload = [ordered]@{
    updated_at     = $NowJst.ToString("yyyy-MM-dd HH:mm:ss") + " JST"
    updated_at_iso = $NowJst.ToString("yyyy-MM-ddTHH:mm:ss+09:00")
    generator      = "powershell"
    indices        = @($IndicesList.ToArray())
    topix_chart    = $TopixChart
    jp_stocks      = @($JpStocksList.ToArray())
    topix17        = @($Topix17List.ToArray())
    watchlist      = @($WatchlistOut.ToArray())
    news           = @($SortedNews)
    aiSummary      = $AiSummary
    meta           = [ordered]@{
        news_count      = $SortedNews.Count
        index_count     = $IndicesList.Count
        jp_stock_count  = $JpStocksList.Count
        topix17_count   = $Topix17List.Count
        watchlist_count = $WatchlistOut.Count
        ai_status       = (Get-PropValue $AiSummary "status")
        elapsed_sec     = $ElapsedSec
        feed_errors     = @($ErrorsList.ToArray())
        engine          = "powershell-5.1"
    }
}

$JsonText = $Payload | ConvertTo-Json -Depth 8
$JsContent = "// Auto-generated by update_data.ps1 — do not edit manually`nwindow.MARKET_DATA = $JsonText;`n"
$Utf8NoBom = New-Object System.Text.UTF8Encoding($false)
[System.IO.File]::WriteAllText($OutPath, $JsContent, $Utf8NoBom)

$ByteLen = $Utf8NoBom.GetByteCount($JsContent)
Write-Host ""
Write-Host ("Saved {0} ({1} bytes) in {2}s" -f $OutPath, $ByteLen, $ElapsedSec) -ForegroundColor Cyan
Write-Host ("  Indices: {0} | Core30: {1} | TOPIX-17: {2} | Watchlist: {3} | News: {4} (markets={5}, economy={6}, politics={7}) | AI: {8} | Errors: {9}" -f $IndicesList.Count, $JpStocksList.Count, $Topix17List.Count, $WatchlistOut.Count, $SortedNews.Count, $CatMarkets, $CatEconomy, $CatPolitics, (Get-PropValue $AiSummary "status"), $ErrorsList.Count)

if ($IndicesList.Count -eq 0 -and $SortedNews.Count -eq 0 -and $JpStocksList.Count -eq 0) {
    exit 1
}
exit 0
