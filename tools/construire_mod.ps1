# Construit le mod « Alger » sur le PC Windows du joueur, de bout en bout.
#
# Prérequis : .NET 10 SDK, Python 3.11+ (pip install geopandas networkx pillow trimesh shapely),
# Euro Truck Simulator 2, et les SCS Conversion Tools (https://modding.scssoft.com/wiki/Documentation/Tools/Conversion_Tools).
#
# Usage (PowerShell, depuis la racine du dépôt ; ajouter -MaxArbres 20000 pour un premier essai léger) :
#   .\tools\construire_mod.ps1 -Jeu "C:\Program Files (x86)\Steam\steamapps\common\Euro Truck Simulator 2" `
#       -Conversion "C:\scs\conversion_tools"
param(
    [Parameter(Mandatory = $true)][string]$Jeu,
    [string]$Conversion = "",
    [string]$DossierMod = "$([Environment]::GetFolderPath('MyDocuments'))\Euro Truck Simulator 2\mod",
    [string]$Travail = "build",
    # nature : premier essai conseillé avec -MaxArbres 20000 (385 000 arbres par défaut)
    [int]$MaxArbres = 0,
    [string]$DistanceMax = "",
    [switch]$SansNature
)
$ErrorActionPreference = "Stop"
New-Item -ItemType Directory -Force $Travail | Out-Null
$net = "data\processed\network_game.json"
$gen = "tools\AlgerMapGen"

Write-Host "1/6 Catalogue des définitions du jeu"
dotnet run -c Release --project $gen -- $net "$Travail\map_essai" alger --game $Jeu --catalog "$Travail\game_catalog.json" --sans-panneaux

Write-Host "2/6 Choix de l'habillage des routes"
python scripts\22_habillage.py --catalog "$Travail\game_catalog.json" --out "$Travail\habillage_resolu.json"
python scripts\27_sens.py --network $net --osm "$Travail\osm_routes.json" --out "$Travail\sens.json"

Write-Host "3/6 Pays, villes et entreprises"
python scripts\24_mod_defs.py --catalog "$Travail\game_catalog.json" --network $net --mod "$Travail\mod" --out "$Travail\entreprises_resolues.json"

Write-Host "4/6 Carte : routes, carrefours, sites, panneaux"
Remove-Item -Recurse -Force "$Travail\map" -ErrorAction SilentlyContinue
dotnet run -c Release --project $gen -- $net "$Travail\map" alger --game $Jeu `
    --habillage "$Travail\habillage_resolu.json" --sens "$Travail\sens.json" --entreprises "$Travail\entreprises_resolues.json" --report "$Travail\rapport_carrefours.csv"
if (-not $SansNature) {
    Write-Host "   nature (AlgerNatureGen) : sol, arbres, côte et mer"
    $natOpts = @()
    if ($MaxArbres -gt 0) { $natOpts += @("--max-arbres", "$MaxArbres") }
    if ($DistanceMax -ne "") { $natOpts += @("--distance-max", $DistanceMax) }
    dotnet run -c Release --project tools\AlgerNatureGen -- "$Travail\map\alger.mbd" data\processed\nature config\nature.json --reseau $net @natOpts
}

$modeles = @()
if ($Conversion -ne "") {
    Write-Host "5/6 Conversion des modèles (panneaux, arbres, mer) avec les SCS Conversion Tools"
    $base = Join-Path $Conversion "base"
    Remove-Item -Recurse -Force (Join-Path $base "model\dz_alger") -ErrorAction SilentlyContinue
    Remove-Item -Recurse -Force (Join-Path $base "model\alger\nature") -ErrorAction SilentlyContinue
    New-Item -ItemType Directory -Force $base | Out-Null
    Copy-Item -Recurse -Force "assets\pix\model" $base
    if (-not $SansNature) { Copy-Item -Recurse -Force "assets\pix_nature\model" $base }
    Push-Location $Conversion; cmd /c "`"$(Join-Path $Conversion 'convert.cmd')`""; Pop-Location  # chemin complet : NoDefaultCurrentDirectoryInExePath peut bloquer « convert.cmd » seul
    $modeles = @((Join-Path $Conversion "rsrc\base\@cache"))
} else {
    Write-Host "5/6 (sauté : pas de -Conversion, les panneaux manqueront)"
}

Write-Host "6/6 Paquet .scs"
$defWorld = @()
if (-not $SansNature) { $defWorld = @("assets\pix_nature\def\world\model.alger_nature.sii") }
python scripts\26_package.py --map "$Travail\map" --defs "$Travail\mod" --panneaux assets\pix --def-world $defWorld --modeles $modeles --out "$Travail\alger.scs"
New-Item -ItemType Directory -Force $DossierMod | Out-Null
Copy-Item -Force "$Travail\alger.scs" $DossierMod
Write-Host "Mod copié dans $DossierMod. Dans le jeu : Gestionnaire de mods > activer « Alger 1:1 »."
Write-Host "Pour l'éditeur : copier $Travail\map dans Documents\Euro Truck Simulator 2\map (ouvrir alger, puis Map > Recompute map)."
