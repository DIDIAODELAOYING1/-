# 数据来源与授权

获取日期：2026-12-02（Asia/Shanghai）。完整URL、快照时间、原始文件SHA-256见 dist/data/sources.json。

1. OpenStreetMap官方地图API： https://api.openstreetmap.org/api/0.6/map?bbox=113.337,23.152,113.370,23.169 。校园边界关系 https://www.openstreetmap.org/relation/12384400 。原始边界通过Overpass获得，后续要素通过官方API获取。派生数据库（GeoJSON和归档数据）按ODbL 1.0提供： https://opendatacommons.org/licenses/odbl/1-0/ 。© OpenStreetMap contributors， https://www.openstreetmap.org/copyright 。建模规则与展示代码可修改使用，数据继续遵守其原授权。
2. 官方校园地图： https://www.scau.edu.cn/17991/list.htm 。网页内PDF仅本地目视核查，未描绘、未作模型纹理、未重分发。示意图并非测绘红线，原图版权归其权利人。
3. 官方面积： https://scau.edu.cn/index.psp ，五山校部4395亩。对照面积不代表经过地理叠加计算的覆盖率。
4. Mapzen Terrain Tiles Skadi： https://s3.amazonaws.com/elevation-tiles-prod/skadi/N23/N23E113.hgt.gz 。目录 https://registry.opendata.aws/terrain-tiles/ ，格式与基准 https://github.com/tilezen/joerd/blob/master/docs/formats.md ，授权及署名 https://github.com/tilezen/joerd/blob/master/docs/attribution.md 。Mapzen / USGS SRTM；SRTM data courtesy of the U.S. Geological Survey。该瓦片是公开融合高程产品，不是本项目新测量的数据。
5. NGA EGM96 15分大地水准面格网（OSGeo镜像）： https://download.osgeo.org/proj/vdatum/egm96_15/egm96_15.gtx 。用于正高到椭球高转换；无须Cesium ion token。
6. CesiumJS 1.147.0： https://github.com/CesiumGS/cesium ，Apache-2.0。随包附其LICENSE.md和ThirdParty.json（如源包提供）。不包含私有账户凭据。

高度标签是OSM记录而非本项目测量；其余建筑高度、未标宽度道路、水位和树形均属于显式估算。树位占位只在已绘绿地内按55m网格生成，不代表实际树位。默认地面颜色仅是规划模型底色，不代表整块地面是草地。
