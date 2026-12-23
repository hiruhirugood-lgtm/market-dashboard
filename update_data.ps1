<#
.SYNOPSIS
  Zero-dependency Windows PowerShell 5.1 fallback data updater for market_dashboard.
  Fetches major indices via Yahoo Finance v8 Chart API and RSS feeds (RSS 2.0, Atom, RDF 1.0),
  writing UTF-8 (no BOM) `market_data.js` matching the exact schema of `update_data.py`.
#>

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$OutPath = Join-Path $ScriptDir "market_data.js"
$JstOffset = [TimeSpan]::FromHours(9)
$NowJst = [DateTimeOffset]::UtcNow.ToOffset($JstOffset)
$UserAgent = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
$MaxSparklinePoints = 28
$MaxItemsPerFeed = 18
$MaxTotalNews = 150

$IndicesConfig = @(
    @{ id="nikkei"; name="日経平均";       short_name="日経225"; symbol="^N225"; tv_symbol="FOREXCOM:JP225";  decimals=2; prefix="";  suffix="";   category="JP" },
    @{ id="sp500";  name="S&P 500";        short_name="S&P500";  symbol="^GSPC"; tv_symbol="FOREXCOM:SPXUSD"; decimals=2; prefix="";  suffix="";   category="US" },
    @{ id="nasdaq"; name="NASDAQ";         short_name="NASDAQ";  symbol="^IXIC"; tv_symbol="FOREXCOM:NSXUSD"; decimals=2; prefix="";  suffix="";   category="US" },
    @{ id="sox";    name="SOX半導体";      short_name="SOX";     symbol="^SOX";  tv_symbol="NASDAQ:SOXX";     decimals=2; prefix="";  suffix="";   category="US" },
    @{ id="dow";    name="NYダウ";         short_name="NYダウ";  symbol="^DJI";  tv_symbol="FOREXCOM:DJI";    decimals=2; prefix="";  suffix="";   category="US" },
    @{ id="usdjpy"; name="ドル円";         short_name="USD/JPY"; symbol="JPY=X"; tv_symbol="FX:USDJPY";       decimals=2; prefix="";  suffix="円"; category="FX" },
    @{ id="us10y";  name="米10年債利回り"; short_name="米10Y";   symbol="^TNX";  tv_symbol="FRED:DGS10";      decimals=3; prefix="";  suffix="%";  category="BOND" },
    @{ id="gold";   name="金 (Gold)";      short_name="金";      symbol="GC=F";  tv_symbol="TVC:GOLD";        decimals=1; prefix="$"; suffix="";   category="CMD" },
    @{ id="crude";  name="WTI原油";        short_name="原油";    symbol="CL=F";  tv_symbol="TVC:USOIL";       decimals=2; prefix="$"; suffix="";   category="CMD" },
    @{ id="vix";    name="VIX指数";        short_name="VIX";     symbol="^VIX";  tv_symbol="CAPITALCOM:VIX";  decimals=2; prefix="";  suffix="";   category="VOL" }
)

$JpStocksConfig = @(
    @{ code="7203"; symbol="7203.T"; name="トヨタ自動車";         short="トヨタ";     sector="自動車・重工"; weight=3.4 },
    @{ code="7011"; symbol="7011.T"; name="三菱重工業";           short="三菱重工";   sector="自動車・重工"; weight=1.6 },
    @{ code="6758"; symbol="6758.T"; name="ソニーG";              short="ソニーG";    sector="電機・半導体"; weight=2.4 },
    @{ code="8035"; symbol="8035.T"; name="東京エレクトロン";     short="東エレク";   sector="電機・半導体"; weight=2.1 },
    @{ code="6857"; symbol="6857.T"; name="アドバンテスト";       short="アドバン";   sector="電機・半導体"; weight=1.8 },
    @{ code="6920"; symbol="6920.T"; name="レーザーテック";       short="レーザー";   sector="電機・半導体"; weight=1.2 },
    @{ code="6146"; symbol="6146.T"; name="ディスコ";             short="ディスコ";   sector="電機・半導体"; weight=1.2 },
    @{ code="6501"; symbol="6501.T"; name="日立製作所";           short="日立";       sector="電機・半導体"; weight=2.0 },
    @{ code="6861"; symbol="6861.T"; name="キーエンス";           short="キーエンス"; sector="電機・半導体"; weight=1.9 },
    @{ code="8306"; symbol="8306.T"; name="三菱UFJ";              short="三菱UFJ";    sector="金融";         weight=2.5 },
    @{ code="8316"; symbol="8316.T"; name="三井住友FG";           short="三井住友";   sector="金融";         weight=1.8 },
    @{ code="9984"; symbol="9984.T"; name="ソフトバンクG";        short="SBG";        sector="情報・通信";   weight=2.0 },
    @{ code="9432"; symbol="9432.T"; name="NTT";                  short="NTT";        sector="情報・通信";   weight=1.7 },
    @{ code="6098"; symbol="6098.T"; name="リクルートHD";         short="リクルート"; sector="情報・通信";   weight=1.8 },
    @{ code="7974"; symbol="7974.T"; name="任天堂";               short="任天堂";     sector="情報・通信";   weight=1.6 },
    @{ code="8058"; symbol="8058.T"; name="三菱商事";             short="三菱商事";   sector="商社・小売";   weight=1.7 },
    @{ code="8001"; symbol="8001.T"; name="伊藤忠商事";           short="伊藤忠";     sector="商社・小売";   weight=1.5 },
    @{ code="9983"; symbol="9983.T"; name="ファーストリテイリング"; short="ファストリ"; sector="商社・小売";   weight=2.1 },
    @{ code="4519"; symbol="4519.T"; name="中外製薬";             short="中外製薬";   sector="医薬・素材";   weight=1.4 },
    @{ code="4063"; symbol="4063.T"; name="信越化学";             short="信越化学";   sector="医薬・素材";   weight=1.6 }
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
    $prop = $Obj.PSObject.Properties[$Name]
    if ($null -ne $prop) { return $prop.Value }
    return $null
}

Write-Host "=== Market Data Update (PowerShell Fallback) ($($NowJst.ToString('yyyy-MM-dd HH:mm:ss')) JST) ===" -ForegroundColor Cyan

$IndicesList = New-Object System.Collections.Generic.List[object]
$ErrorsList = New-Object System.Collections.Generic.List[string]

Write-Host "`n[1/2] Fetching market indices..."
foreach ($cfg in $IndicesConfig) {
    $sym = $cfg.symbol
    $enc = [Uri]::EscapeDataString($sym)
    $decimals = [int]$cfg.decimals
    try {
        $json1d = Get-Utf8TextFromUrl "https://query1.finance.yahoo.com/v8/finance/chart/${enc}?range=1d&interval=5m"
        $obj1d = $json1d | ConvertFrom-Json
        $res1d = $obj1d.chart.result[0]
        $meta = $res1d.meta

        $priceObj = Get-PropValue $meta "regularMarketPrice"
        $prevObj = Get-PropValue $meta "previousClose"
        if ($null -eq $prevObj) {
            $prevObj = Get-PropValue $meta "chartPreviousClose"
        }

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
            $json5d = Get-Utf8TextFromUrl "https://query1.finance.yahoo.com/v8/finance/chart/${enc}?range=5d&interval=1d"
            $obj5d = $json5d | ConvertFrom-Json
            $res5d = $obj5d.chart.result[0]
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

        $entry = [ordered]@{
            id          = $cfg.id
            name        = $cfg.name
            short_name  = $cfg.short_name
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
        $IndicesList.Add($entry)
        $sign = if ($entry.change -ge 0) { "+" } else { "" }
        Write-Host ("  [OK] {0} ({1}): {2} ({3}{4}%)" -f $entry.name, $sym, $entry.price, $sign, $entry.change_pct) -ForegroundColor Green
    } catch {
        $msg = "Index ${sym}: $($_.Exception.Message)"
        $ErrorsList.Add($msg)
        Write-Host "  [ERR] $msg" -ForegroundColor Red
    }
}

Write-Host "`n[2/3] Fetching JP blue-chip stocks for heatmap..."
$JpStocksList = New-Object System.Collections.Generic.List[object]
foreach ($scfg in $JpStocksConfig) {
    $sym = $scfg.symbol
    try {
        $enc = [Uri]::EscapeDataString($sym)
        $json = Get-Utf8TextFromUrl "https://query1.finance.yahoo.com/v8/finance/chart/${enc}?range=1d&interval=1d"
        $obj = $json | ConvertFrom-Json
        $meta = $obj.chart.result[0].meta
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
Write-Host ("  [OK] JP Heatmap Stocks: {0}/{1}" -f $JpStocksList.Count, $JpStocksConfig.Count) -ForegroundColor Green

Write-Host "`n[3/3] Fetching RSS news feeds..."
$NewsList = New-Object System.Collections.Generic.List[object]
$SeenTitles = New-Object 'System.Collections.Generic.HashSet[string]'
$SeenLinks = New-Object 'System.Collections.Generic.HashSet[string]'

foreach ($fcfg in $FeedsConfig) {
    $source = $fcfg.source
    try {
        $xmlText = Get-Utf8TextFromUrl $fcfg.url
        $xmlText = $xmlText.TrimStart([char]0xFEFF)
        # Strip illegal XML 1.0 control characters if any
        $xmlText = [regex]::Replace($xmlText, "[\x00-\x08\x0B\x0C\x0E-\x1F]", "")

        $xmlDoc = New-Object System.Xml.XmlDocument
        $xmlDoc.XmlResolver = $null
        $xmlDoc.LoadXml($xmlText)

        # Match RSS 2.0 <item>, RDF/RSS 1.0 <item>, and Atom <entry> regardless of namespace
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

$CatMarkets = @($SortedNews | Where-Object { $_.category -eq "markets" }).Count
$CatEconomy = @($SortedNews | Where-Object { $_.category -eq "economy" }).Count
$CatPolitics = @($SortedNews | Where-Object { $_.category -eq "politics" }).Count

$Payload = [ordered]@{
    updated_at     = $NowJst.ToString("yyyy-MM-dd HH:mm:ss") + " JST"
    updated_at_iso = $NowJst.ToString("yyyy-MM-ddTHH:mm:ss+09:00")
    generator      = "powershell"
    indices        = @($IndicesList.ToArray())
    jp_stocks      = @($JpStocksList.ToArray())
    news           = @($SortedNews)
    meta           = [ordered]@{
        news_count     = $SortedNews.Count
        index_count    = $IndicesList.Count
        jp_stock_count = $JpStocksList.Count
        feed_errors    = @($ErrorsList.ToArray())
        engine         = "powershell-5.1"
    }
}

$JsonText = $Payload | ConvertTo-Json -Depth 6
$JsContent = "// Auto-generated by update_data.ps1 — do not edit manually`nwindow.MARKET_DATA = $JsonText;`n"
$Utf8NoBom = New-Object System.Text.UTF8Encoding($false)
[System.IO.File]::WriteAllText($OutPath, $JsContent, $Utf8NoBom)

$ByteLen = $Utf8NoBom.GetByteCount($JsContent)
Write-Host ""
Write-Host "Saved $OutPath ($ByteLen bytes)" -ForegroundColor Cyan
Write-Host ("  Indices: {0} | News: {1} (markets={2}, economy={3}, politics={4}) | Errors: {5}" -f $IndicesList.Count, $SortedNews.Count, $CatMarkets, $CatEconomy, $CatPolitics, $ErrorsList.Count)

if ($IndicesList.Count -eq 0 -and $SortedNews.Count -eq 0) {
    exit 1
}
exit 0
