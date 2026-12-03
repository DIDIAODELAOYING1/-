"""Open and verify the new data layers in the installed QGIS runtime."""
import json
import os
from pathlib import Path
import sys

from osgeo import gdal
from qgis.PyQt.QtCore import QSize
from qgis.PyQt.QtGui import QColor
from qgis.core import (Qgis, QgsApplication, QgsCoordinateReferenceSystem, QgsDistanceArea, QgsFillSymbol,
                       QgsLineSymbol, QgsMapRendererParallelJob, QgsMapSettings, QgsMarkerSymbol, QgsProject,
                       QgsRasterLayer, QgsReferencedRectangle, QgsVectorLayer)


def main():
    out=Path(sys.argv[1]).resolve()
    os.environ['QT_QPA_PLATFORM']='offscreen'
    app=QgsApplication([],False)
    app.setPrefixPath(os.environ['QGIS_PREFIX_PATH'],True)
    app.initQgis()
    project=QgsProject.instance()
    project.setTitle('华南农业大学五山校部 · 照片建模、道路与植被核验')
    project.setCrs(QgsCoordinateReferenceSystem('EPSG:4326'))
    project.setFilePathStorage(Qgis.FilePathType.Relative)
    colors={'display_extent':'#dadfce','campus_boundary':'#eceddf','water':'#76a7ba','green':'#94ab78','sports':'#a8bc91',
            'public':'#cfc4ab','roads_context':'#868b83','road_links':'#b35934','buildings':'#faf4e7',
            'key_landmarks':'#9b5240','photo_cameras':'#416f83','photo_vegetation':'#be8743',
            'reconstructed_sports':'#a56a4b','marked_landmarks':'#95402d',
            'vegetation_zones':'#abcd95','vegetation_trees':'#426b4e'}
    report={'version':Qgis.QGIS_VERSION,'gdal':gdal.VersionInfo('RELEASE_NAME'),'layers':{},'distance_checks':[]}
    reference=out/'sentinel-campus.tif'
    if reference.exists():
        raster=QgsRasterLayer(str(reference),'Sentinel-2 · 校园空间参考')
        assert raster.isValid()
        project.addMapLayer(raster)
        project.layerTreeRoot().findLayer(raster.id()).setItemVisibilityChecked(False)
    ndvi=QgsRasterLayer(str(out/'sentinel-ndvi.tif'),'Sentinel-2 · NDVI 与红光反射率')
    assert ndvi.isValid() and ndvi.bandCount()==2
    project.addMapLayer(ndvi)
    project.layerTreeRoot().findLayer(ndvi.id()).setItemVisibilityChecked(False)
    for key,color in colors.items():
        layer=QgsVectorLayer(f"{out/'五山校部.gpkg'}|layername={key}",key,'ogr')
        assert layer.isValid() and layer.crs().authid()=='EPSG:4326',key
        rows=list(layer.getFeatures())
        assert rows and all(row.hasGeometry() and row.geometry().isGeosValid() for row in rows),key
        report['layers'][key]={'count':len(rows),'crs':layer.crs().authid(),'valid':True}
        if key=='buildings':
            assert len(set(row['feature_id'] for row in rows))==669
        if key=='road_links':
            d=QgsDistanceArea()
            d.setSourceCrs(layer.crs(),project.transformContext())
            assert d.setEllipsoid('WGS84')
            for row in rows:
                actual=d.measureLength(row.geometry())
                assert abs(actual-row['route_m'])<.35
                report['distance_checks'].append([row['from_parcel'],row['to_parcel'],round(actual,2)])
        if key in ('roads_context','road_links'):
            symbol=QgsLineSymbol.createSimple({'line_color':color,'line_width':'.28' if key=='roads_context' else '.76'})
        elif key in ('key_landmarks','photo_cameras','photo_vegetation','marked_landmarks','vegetation_trees'):
            symbol=QgsMarkerSymbol.createSimple({'color':color,'size':'1.05' if key=='vegetation_trees' else '2.6',
                                                 'outline_style':'no'})
        else:
            symbol=QgsFillSymbol.createSimple({'color':color,'outline_color':'#778578',
                 'outline_style':'solid' if key in ('campus_boundary','buildings','display_extent') else 'no','outline_width':'.16'})
        layer.renderer().setSymbol(symbol)
        project.addMapLayer(layer)
        if key=='display_extent':
            project.viewSettings().setDefaultViewExtent(QgsReferencedRectangle(layer.extent(),layer.crs()))
    dest=out/'五山校部.qgz'
    assert project.write(str(dest))
    expected=len(project.mapLayers())
    project.clear()
    assert project.read(str(dest)) and len(project.mapLayers())==expected
    assert all(layer.isValid() for layer in project.mapLayers().values())
    settings=QgsMapSettings()
    settings.setDestinationCrs(project.crs())
    settings.setExtent(project.mapLayersByName('display_extent')[0].extent())
    settings.setOutputSize(QSize(1500,920))
    settings.setBackgroundColor(QColor('#f3f2ec'))
    visible=[node.layer() for node in project.layerTreeRoot().findLayers() if node.isVisible()]
    for filename,hidden in [('道路连通校核.png',('vegetation_trees','vegetation_zones')),
                            ('校园植被核验.png',('road_links',))]:
        settings.setLayers([layer for layer in visible if layer.name() not in (*hidden,'photo_cameras','photo_vegetation')])
        render=QgsMapRendererParallelJob(settings)
        render.start()
        render.waitForFinished()
        assert render.renderedImage().save(str(out/filename))
    report['project_reopened']=True
    report['has_imagery']=reference.exists()
    report['has_ndvi']=True
    (out/'qgis-validation.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8')
    print('QGIS_PHOTO',report,flush=True)
    project.clear()


if __name__=='__main__':
    main()
