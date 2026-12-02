# SC AU 开源集成与3D Tiles升级版

原有文件全部保留。新页面在 `dist/upgrade/index.html`；双击 `start-upgrade.bat` 后访问 http://localhost:8765/upgrade/ 。原版仍在 http://localhost:8765/ 。运行现成网页仅需Python提供静态HTTP服务，不需要安装建模依赖、不需要API Key。

新成果：669个体块（292 OSM + 377 Overture）、21个建筑分区、9个分层3D Tiles集合、159个GLB载荷；远近两级建筑LOD按SSE实际切换。道路、水域、绿地、地形和体育场地继续使用原版数据。完整交换模型为 `dist/upgrade/campus-integrated.glb`，网页不全量加载这个文件。

安装前评估：`dist/upgrade/opensource-assessment.html`；集成和完整性报告：`dist/upgrade/report.html`。模型、GIS、验证记录和来源均在 `dist/upgrade/`。

## 重建

在工程目录使用独立Python环境；没有安装Java、Blender、OSM2World、BlenderGIS或Blosm的必要：

```powershell
python -m venv --system-site-packages .upgrade-venv
.upgrade-venv/Scripts/python.exe -m pip install -r integration-requirements.txt
.upgrade-venv/Scripts/python.exe scripts/upgrade/download_overture.py
.upgrade-venv/Scripts/python.exe scripts/upgrade/build_upgrade.py
.upgrade-venv/Scripts/python.exe scripts/upgrade/validate_upgrade.py
.upgrade-venv/Scripts/python.exe scripts/upgrade/make_upgrade_report.py
```

默认复用归档的Overture与原版OSM/DEM，重建不重复请求数据。Overture固定发布版2026-11-18.0未来可能从在线服务移除；随包归档可继续重建。`data/upgrade/runtime-versions.json`记录本次实际依赖版本。不要直接运行原版build_campus.py来重建新版本；新适配器只写upgrade目录。

## 复用与许可

map2model固定提交97458a08f324417b980c1f31f8592d75be44735d。未修改的后端源文件、LICENSE和README在 `integrations/map2model/`。通过merge_buildings、BuildingFeature、BuildingLocal、extrude_buildings调用真实接口，没有另写三角化或空间判重。新适配器位于 `scripts/upgrade/`，采用AGPL-3.0-or-later并附许可证；原有网页与代码未改标许可证。

Overture官方客户端2.1.1用于下载2093条完整记录，保留GERS ID、sources和属性。校内677个候选中279个与OSM重复，377个补充；31个候选单独保存：10个无效/边界归属不明确，21个与已绘球场/水域重叠超过35%。实际补充来源均为Qian Shi等East Asian Buildings（doi:10.5281/zenodo.8174931，CC BY4.0），经Overture建筑主题按ODbL提供。数据日期不代表现状测绘日期。

## 重要范围限制

新669个已获建筑全部建模。3个带OSM高度标签，8个按楼层估算，658个按类型估算；新增377个均为显式12m估算。没有随机建筑。边界仍2.559km²，和官网面积比87.35%，不是几何覆盖率；真实建筑覆盖率未知。新轮廓可能是机器学习屋顶轮廓，未逐栋实测。

WGS84输入，AEQD米制中间坐标，EGM96→椭球高，再经ECEF转统一ENU；glTF的X东/Y上/-Z北。3D Tiles根transform为ENU→ECEF，不重复换轴、不强行做GCJ转换。LOD细级保留真实轮廓，粗级只作为视距简化；完整属性仍在buildings.geojson。

## 已完成核查

437个原有文件哈希未改变；669个源ID唯一，全部旧OSM对象保留；159个瓦片包围盒与材质验证通过；实际导出轮廓误差小于0.02m阈值（仅对输入而言）。桌面/手机尺寸的旋转、缩放、俯视、图层和LOD切换通过，原页面继续运行。浏览器为Edge无头软件WebGL，不是实际手机硬件性能认证。
