# SC AU 3D CAMPUS

华南农业大学五山校区的3D地图。当前展示入口为 [五山校园沙盘](https://scau-wushan-3d-campus.pages.dev/)。

## 运行当前 Three.js 版

从仓库根目录执行以下命令。沙盘包含三个校园地块和 669 条建筑记录，默认加载第七阶段，并保留建筑搜索、参考视角与各建筑的资料来源。

```powershell
Set-Location .\three-campus
npm.cmd ci
npm.cmd run dev
```

打开 `http://127.0.0.1:8782/`。`npm.cmd run build` 生成静态站点到 `three-campus/dist/`，也可以用 `npm.cmd run preview` 验证构建。仓库中的 `three-campus/public/data/` 含已审计的 GLB、压缩场景数据及开放地图数据许可，可独立运行当前沙盘。

Blender、QGIS、建筑处理与发布脚本见 `three-campus/scripts/` 和 [Three.js 工程说明](three-campus/README.md)。第三阶段的 Blender 批处理、导出和校验脚本也保存在 `scripts/phase3/`。完整重建需使用本地归档的 GIS 项目、Blender 原生工程和参考原图。发布时只纳入获准共享且场景需要的资源。

## 更新 GitHub

在仓库根目录修改项目后，检查 `git status --short`，按明确路径暂存需要的文件，再提交和推送。

```powershell
git status --short
git add -- README.md
git diff --cached --stat
git commit -m "说明修改内容"
git push
```

三维资源变化时，先按 Three.js 工程说明生成和审计公开产物。将审核通过的文件同步到项目中的 `three-campus/public/data/`，新文件需要通过确切路径加入 Git。原始场景 `.json` 可能内嵌照片，不能作为公开资源整体加入；本机密钥、Blender 工程原件、私有参考图和临时导出均单独保存。

## 第一阶段 CesiumJS 归档

这是以真实 OSM 数据构建的五山校部三维轮廓首版，覆盖 OSM 关系 12384400 的全部三个地块。**它还不能认定为现实校园的完整复原**：OSM 边界面积为 2.559 km²，官网公布的五山校部面积为 2.930 km²；真实边界及建筑总量仍待学校 GIS 或测绘数据核实。

### 直接运行

Windows 安装 Python 3 后，双击 `start.bat`，浏览器打开 http://localhost:8765 。也可在项目目录执行：

```powershell
python -m http.server 8765 --bind 127.0.0.1 --directory dist
```

运行现成网页仅需 Python，无须安装建模依赖。CesiumJS 1.147.0、模型与 GIS 文件均已本地打包；不需要 Cesium ion Token、在线底图或付费服务。首次加载所有模型，不依赖运行时 GIS API。需要支持 WebGL 2 的 Chrome、Edge、Firefox 或 Safari。直接双击 HTML 会受本地文件安全策略限制，请使用 HTTP。

左键拖动平移、右键拖动旋转、滚轮缩放。触屏双指缩放和旋转。左侧可以切换图层及俯视/倾斜视角；右侧提供全景、北向、放大和缩小。手机默认折叠面板。数据完整性入口与完整报告均在网页中。

## 成果位置

- `dist/index.html`、`app.js`、`style.css`：可独立运行的 CesiumJS 网页。
- `dist/data/boundary.geojson`：OSM 校园边界，三个多边形；不是法定红线。
- `dist/data/buildings.geojson`：292 个建筑轮廓，保留 OSM ID、源标签、高度来源及估算标记。
- `dist/data/roads.geojson`、`water.geojson`、`green.geojson`：道路、水系与植被区域。
- `dist/data/sports.geojson`、`public.geojson`、`trees.geojson`：体育场地、公共空间和植被占位。
- `dist/data/unverified_buildings.geojson`：162 个周边建筑对象，校园归属未核实，默认不渲染。
- `dist/data/building_pois_without_footprints.geojson`：1 个只有点位而无平面轮廓的建筑，未编造模型。
- `dist/data/manifest.json`：坐标、计数、分层模型清单和分区信息。
- `dist/models/campus.glb`：完整分层三维场景；`buildings.glb` 为合并建筑模型，`buildings-individual.glb` 保留每栋建筑节点及元数据。
- `dist/models/building-tiles/`：500 m 分区建筑模型及远距屋面 LOD。
- `scripts/build_campus.py`：从归档数据重建全部 GIS 与 GLB。
- `data/raw/`：OSM XML / 原始查询结果、高程原始文件和 EGM96 格网。
- `dist/report.html`、`SOURCES.md`：完整性报告、来源及授权说明。

## 重新建模

```powershell
python -m pip install -r requirements.txt
python scripts/build_campus.py
```

默认使用已归档的快照，不重新请求在线服务。若需刷新，可先备份 `data/raw/`，移走需要更新的原文件，再运行 `python scripts/acquire_data.py` 与 `python scripts/normalize_osm.py`。更新结果必须重新检查边界和报告中的统计。官网示意图仅用于核对名称与范围，未描绘或分发其图像。

## Blender（可选）

本项目使用 Python + Shapely + trimesh 直接生成 GLB，没有安装或依赖 Blender。提供 `scripts/import_blender.py` 方便后续编辑：

```powershell
blender --background --python scripts/import_blender.py -- dist/models/campus.glb
```

该可选导入脚本未在本环境执行。也可在 Blender 菜单中导入 `campus.glb`；1 单位为 1 米。建筑独立编辑请导入 `buildings-individual.glb`。

## 坐标及高度

输入输出 GeoJSON 为 WGS84（经度、纬度）；中间计算使用以 113.3532°E、23.1606°N 为中心的 AEQD 米制投影，度量不使用经纬度直接缩放。最终所有顶点经 WGS84 ECEF 转局部 ENU，统一原点为经度 113.3532°、纬度 23.1606°、椭球高 0 m。glTF 为右手 Y 向上，X=东，Y=上，-Z=北；Cesium 通过 ENU 矩阵定位，比例 1:1。

地形为 Mapzen Skadi N23E113、1 角秒（约 30 m）、EGM96 正高。利用 EGM96 15 分格网计算 `h = H + N` 转为椭球高；中心大地水准面差约 -6.741 m。仅能表现山丘级起伏，不能当作现状测量；雷达高程可能含建筑与树冠偏差。湖面高度取轮廓周围 DEM 中位数，非实测水位；建筑底面取轮廓中心 DEM 高程，未推算真实地基。道路宽度和树形均含明确估算。

292 个建筑中，3 个带 OSM height，8 个按已知楼层 × 3.3 m，281 个按建筑类型估算（通用 12 m、大学教学 16.5 m、宿舍住宅 19.8 m 等）。OSM 高度标签也未进行独立实测核验。所有估算可在 GeoJSON 属性中追溯。

## 性能

全场景约 4.29 万三角形，合并 GLB 约 2.1 MB。建筑按 500 m 网格合并并受视锥剔除；并发加载桌面 4、手机 2。植被使用低面数占位，远距隐藏；请求渲染模式减少空闲功耗，手机限制分辨率与抗锯齿。提供屋面简化 LOD 文件供后续远距流式场景使用，当前网页保留所有建筑体块，不在概览时舍弃建筑。未进行真实手机硬件的性能基准测试。

数据衍生数据库遵循 ODbL；地图界面保留 OpenStreetMap attribution。详见 SOURCES.md。工程不包含 Cesium ion 或第三方私有密钥。
