# 五山校园沙盘

## 第七阶段

默认入口使用 `public/data/phase7-campus.json`。点选建筑后，在右侧详情点击「改名」。改名随浏览器本地存储按建筑 ID 保存。已有名称仍可用于搜索，也可以恢复资料名称。

统一地面在 Three.js 展示层处理。原始 WGS84 与 AEQD/ENU 坐标、地形及 Blender 文件继续作为资料保存。以每个 GLB 的实际底部计算平移量。地上建筑使用 `Y=0`（Blender 的 `Z=0`），园路、水面等使用明确分层，历史地形场景可用 `?view=photo` 打开。

从 Codex 工作区根目录执行第七阶段的可复现步骤。它们使用前序阶段存档的轮廓、模型及照片资料。

```powershell
$phasePython = '.\work\pro-modeling\.venv\Scripts\python.exe'
$scripts = '.\work\campus-site\three-campus\scripts'
& 'D:\blender.exe' --background --python-exit-code 1 --python "$scripts/build_phase7_admin.py" -- '.\work\phase6\models.json' '.\outputs\phase7\models' '.\work\campus-site\three-campus\public\data\photo'
& $phasePython "$scripts/prepare_phase7.py"
Push-Location '.\work\campus-site\three-campus'
& 'D:\npm.cmd' run build
Pop-Location
& $phasePython "$scripts/make_portable_viewer.py" --phase7
& '.\work\upgrade-env\Scripts\python.exe' "$scripts/check_phase7.py" '.\outputs\五山校园沙盘-第七阶段.html' '.\outputs\phase7'
```

建筑数据库在 `outputs/phase7/建筑名称数据库.json` 和同名 GeoPackage 内。`review_amap_names.py --check` 检查是否存在本地 `AMAP_WEB_SERVICE_KEY`。在[高德开放平台控制台](https://console.amap.com/dev/key/app)创建应用并选择 Web 服务类型。凭据配置在 Windows 用户环境变量中。查询将轮廓批量转换到 GCJ‑02 后再与高德点对照，复核候选输出到本地终端，原始坐标使用 WGS84。

Git 提交只包含代码、运行说明和依赖清单。`public/data`、离线网页、私有图片、模型交付和凭据均通过本地交付目录管理。

## 公开版构建与更新

从 Codex 工作区根目录运行以下命令。每次使用一个新的构建目录。

```powershell
$release = Join-Path (Get-Location) 'work/publication/release-next'
$audit = Join-Path (Get-Location) 'outputs/publication/资源审计.json'
$releasePython = '.\work\upgrade-env\Scripts\python.exe'
$scripts = '.\work\campus-site\three-campus\scripts'
Push-Location '.\work\campus-site\three-campus'
try {
    & 'D:\npm.cmd' run build -- --mode public-deploy --outDir $release
    if ($LASTEXITCODE -ne 0) { throw '前端构建失败' }
} finally {
    Pop-Location
}
& $releasePython "$scripts/prepare_public_release.py" $release $audit
if ($LASTEXITCODE -ne 0) { throw '发布资源审计失败' }
```

公开版脚本依据场景索引复制 GLB 并无损压缩场景数据。它会剥离相机数据中的原图缩略图，检查模型资源、路径和凭据，并打包带署名与许可说明的可公开地图数据。将构建目录的内容提交给托管平台。通过 Cloudflare Pages Direct Upload 发布时，上传以 `index.html` 所在目录为根的 ZIP。若要用私有 GitHub 仓库自动部署，在 Cloudflare Pages 创建具有官方 GitHub 授权的 Git 集成项目，并在构建环境中提供已审核的发布资源。生产构建依赖原工作区的地理数据与模型，只有代码的仓库无法生成完整发布包。

用无登录桌面浏览器重新核验公开网址。检查脚本默认使用已安装的 Microsoft Edge，参数依次为站点网址、产出目录和 `--name` 报告前缀。

```powershell
& $releasePython "$scripts/check_public_release.py" 'https://scau-wushan-3d-campus.happylarch28.chatgpt.site/' '.\outputs\publication' --name '公开网站'
```

## 第六阶段照片版

`?view=photo` 载入 `public/data/photo-campus.json`。旧全校版为 `?view=baseline`，试点为 `?view=pilot`，原 CesiumJS 项目仍位于上级工程。照片版在导览中提供 10 个校园照片机位，三个地标和三个运动场可按名称搜索定位。用户标注落位参数和运动场来源见 `scripts/marked_sites.py`。

即开离线网页在工作区的 `outputs/五山校园沙盘-照片重建版.html`。报告在 `outputs/phase6/第六阶段照片重建报告.html`。QGIS 工程通过相对路径读取同目录的 GeoPackage 和 Sentinel 影像。

前端重建复用已有依赖并执行 `D:\npm.cmd run build`。完整的本地重建从工作区根目录运行。原始照片可读取 Windows 临时目录中的本次附件，也可复用报告目录保存的原件。

```powershell
$phasePython = '.\work\pro-modeling\.venv\Scripts\python.exe'
$scripts = '.\work\campus-site\three-campus\scripts'
& $phasePython "$scripts/prepare_photo_campus.py"
& 'D:\blender.exe' --background --factory-startup --python-exit-code 22 --python "$scripts/build_photo_assets.py" -- '.\work\phase6\models.json' '.\outputs\phase6' '.\work\campus-site\three-campus\public\data\photo'
& 'D:\bin\python-qgis-ltr.bat' "$scripts/photo_qgis.py" '.\outputs\phase6\gis'
Push-Location '.\work\campus-site\three-campus'
& 'D:\npm.cmd' run build
Pop-Location
& $phasePython '.\work\phase5\make_portable_viewer.py' --photo
```

已有影像可直接复用，重建裁片的脚本为 `fetch_photo_satellite.py`。浏览器核验使用 `check_photo_browser.py` 跑本地服务和 `--file` 两种入口。

## 第五阶段 A+B 记录

React、TypeScript、Vite 和 Three.js 的独立原型，试点覆盖第三教学楼、图书馆和行政楼片区。原 CesiumJS 网页仍在主工程的 `dist/upgrade/`。

## 运行

交付包内双击 `start-three-campus.bat`，打开窗口显示的本地地址。它直接运行预构建网页，联网安装依赖仅在重建前端时需要。

在工作区开发前端可使用以下命令。

```powershell
Set-Location '.\work\campus-site\three-campus'
& 'D:\npm.cmd' ci
& 'D:\npm.cmd' run dev
& 'D:\npm.cmd' run build
```

打开 [本地原型](http://127.0.0.1:8782/)。桌面拖动旋转、右键拖动平移、滚轮缩放。手机单指旋转、双指缩放和平移。可以点建筑实体或标签，从导览中按名称或完整建筑 ID 查询。顶部北针切换到正北俯视，房屋按钮恢复 45° 鸟瞰。

## 数据与模型

- `public/data/campus.json` 为浏览器需要的地形、真地理图层、建筑参数与 OSM 对照 ID。三个 GLB 位于同一目录。
- 原始经纬度为 EPSG:4326。地形生成复用学校项目原有 AEQD 米制投影、ENU 原点、SRTM 及 EGM96 改正。GLB 和地形采用共同 Y 向上场景，再统一减去视图平移量。
- `outputs/phase5/gis` 包含裁切 GeoJSON、GeoPackage、可打开的相对路径 QGIS 工程、建筑 ID 表、行政楼屋面建模参数与坐标系统。
- 建筑高度分级见 ID 表。行政楼和图书馆主楼采用学校公布的层数推算。行政楼的绿瓦坡屋面采用航拍参考几何。

从原校园工作区根目录重建地理数据时，先由 `prepare_admin_roof.py` 生成行政楼源参数，通过 `D:\blender.exe` 执行 `build_admin_roof.py`，图书馆调用 `export_landmark.py`。也可复用交付中已生成的行政楼和图书馆 GLB，再用现有 Python 3.12 GIS 环境执行下列命令。

```powershell
$env:PYTHONDONTWRITEBYTECODE = '1'
$phasePython = '.\work\pro-modeling\.venv\Scripts\python.exe'
& $phasePython '.\work\campus-site\three-campus\scripts\prepare_scene.py' --workspace . --gis-output '.\outputs\phase5\gis'
$env:QT_QPA_PLATFORM = 'offscreen'
& 'D:\bin\python-qgis-ltr.bat' '.\work\campus-site\three-campus\scripts\check_qgis.py' prototype '.\outputs\phase5\gis\campus-prototype.gpkg' '.\outputs\phase5\gis\geojson' '.\outputs\phase5\qgis-validation.json' '.\outputs\phase5\gis\campus-prototype.qgz'
```

以上源数据重建命令需带有旧版 GIS、Blender 工程和地形的原校园工作区。解压后的交付包可独立运行前端。
