"""Validate data through the installed QGIS and save a portable QGIS map project."""
import json
import os
from pathlib import Path
import sys

from osgeo import gdal
from qgis.core import (Qgis, QgsApplication, QgsCoordinateReferenceSystem, QgsProject,
                       QgsFillSymbol, QgsLineSymbol, QgsMarkerSymbol, QgsRectangle, QgsVectorLayer)


def main():
    mode, gpkg, geojson, output, *other = sys.argv[1:]
    gpkg, geojson, output = map(Path, (gpkg, geojson, output))
    app = QgsApplication([], False)
    app.setPrefixPath(os.environ['QGIS_PREFIX_PATH'], True)
    app.initQgis()
    project = QgsProject.instance()
    colors = {'boundary': '#e5ebde', 'roads': '#8c908b', 'green': '#84ac78',
              'water': '#6faabc', 'sports': '#bad196', 'trees': '#356744', 'buildings': '#f9f6ef',
              'public': '#c6c6b9'}
    report = {}
    order = ['boundary', 'green', 'sports', 'public', 'water', 'roads', 'trees', 'buildings']
    for name in order:
        in_package = mode == 'prototype' or name in ('boundary', 'green', 'water', 'roads', 'buildings')
        uri = f'{gpkg.resolve().as_posix()}|layername={name}' if in_package else str(geojson / f'{name}.geojson')
        layer = QgsVectorLayer(uri, name, 'ogr')
        assert layer.isValid(), (name, uri)
        rows = list(layer.getFeatures())
        assert layer.crs().authid() == 'EPSG:4326'
        assert all(f.hasGeometry() and not f.geometry().isEmpty() and f.geometry().isGeosValid() for f in rows), name
        report[name] = dict(feature_count=len(rows), crs=layer.crs().authid(), valid=True,
                            provider=layer.providerType(), input=gpkg.name if in_package else f'{name}.geojson')
        field = 'building_id' if mode == 'prototype' else 'feature_id'
        if name == 'buildings':
            report[name]['unique_ids'] = sorted({str(f[field]) for f in rows})
        if mode == 'prototype':
            if name == 'roads':
                symbol = QgsLineSymbol.createSimple({'line_color': colors[name], 'line_width': '0.25'})
            elif name == 'trees':
                symbol = QgsMarkerSymbol.createSimple({'color': colors[name], 'size': '1.4', 'outline_style': 'no'})
            else:
                symbol = QgsFillSymbol.createSimple({'color': colors[name], 'outline_color': '#738475',
                                                     'outline_style': 'solid' if name in ('boundary', 'buildings') else 'no',
                                                     'outline_width': '0.22'})
            layer.renderer().setSymbol(symbol)
            project.addMapLayer(layer)
            if name == 'boundary':
                extent = QgsRectangle(layer.extent())
                extent.scale(1.05)
                project.viewSettings().setDefaultViewExtent(extent_with_crs(extent, layer.crs()))
    result = {'version': Qgis.QGIS_VERSION, 'gdal': gdal.VersionInfo('RELEASE_NAME'), 'provider': 'QGIS / OGR',
              'layers': report, 'passed': True}
    if mode == 'prototype':
        qgz = Path(other[0]).resolve()
        project.setTitle('SC AU 3D CAMPUS · Wushan prototype data')
        project.setCrs(QgsCoordinateReferenceSystem('EPSG:4326'))
        project.setFilePathStorage(Qgis.FilePathType.Relative)
        assert project.write(str(qgz)), qgz
        project.clear()
        assert project.read(str(qgz)) and len(project.mapLayers()) == len(order)
        assert all(layer.isValid() for layer in project.mapLayers().values())
        result['project_reopened'] = qgz.name
    output.write_text(json.dumps(result, indent=2), encoding='utf-8')
    print('QGIS_AUDIT', Qgis.QGIS_VERSION, {name: row['feature_count'] for name, row in report.items()}, flush=True)
    project.clear()
    del rows, layer


def extent_with_crs(extent, crs):
    from qgis.core import QgsReferencedRectangle
    return QgsReferencedRectangle(extent, crs)


if __name__ == '__main__':
    main()
