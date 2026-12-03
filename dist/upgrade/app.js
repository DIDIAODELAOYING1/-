'use strict';
(async function(){
 const $=id=>document.getElementById(id),C=window.Cesium;
 const errors=[];window.campusQA={ready:false,errors,loadedLayers:[],mode:'oblique'};
 function fail(e){errors.push(String(e));$('loading').style.display='none';$('errorBox').hidden=false;$('errorBox').textContent='场景加载失败：'+e+'。请通过 HTTP 启动项目，并使用支持 WebGL 2 的浏览器。';console.error(e)}
 try{
  if(!C)throw new Error('CesiumJS 未能加载');
  const manifest=await fetch('data/manifest.json').then(r=>{if(!r.ok)throw Error(r.status);return r.json()});window.campusManifest=manifest;
  const blenderCampus=await window.loadBlenderCampusIndex();
  const s=manifest.stats;$('buildingCount').textContent=blenderCampus?.building_count??s.buildings;
  C.Ion.defaultAccessToken=''; window.campusTilesets={}; window.campusQA.tileLoads=[]; window.campusQA.tileFailures=[];
  const mobile=matchMedia('(max-width:760px)').matches;document.body.classList.toggle('mobile',mobile); C.RequestScheduler.maximumRequestsPerServer=mobile?4:8;
  const viewer=new C.Viewer('cesiumContainer',{animation:false,timeline:false,baseLayerPicker:false,baseLayer:false,geocoder:false,homeButton:false,sceneModePicker:false,navigationHelpButton:false,fullscreenButton:false,selectionIndicator:false,infoBox:false,skyBox:false,skyAtmosphere:false,globe:false,shadows:false,requestRenderMode:true,maximumRenderTimeChange:Infinity,msaaSamples:mobile?1:4,contextOptions:{webgl:{alpha:true,antialias:!mobile,preserveDrawingBuffer:true}}});
  window.campusViewer=viewer;const scene=viewer.scene;
  scene.backgroundColor=C.Color.fromCssColorString('#edf2ef');scene.fog.enabled=false;scene.highDynamicRange=false;
  if(scene.sun)scene.sun.show=false;if(scene.moon)scene.moon.show=false;scene.postProcessStages.fxaa.enabled=!mobile;
  const lightFrame=C.Transforms.eastNorthUpToFixedFrame(C.Cartesian3.fromDegrees(...manifest.origin));
  scene.light=new C.DirectionalLight({direction:C.Matrix4.multiplyByPointAsVector(lightFrame,new C.Cartesian3(.5,.4,-1),new C.Cartesian3()),intensity:1.3});
  scene.screenSpaceCameraController.minimumZoomDistance=100;scene.screenSpaceCameraController.maximumZoomDistance=20000;
  scene.screenSpaceCameraController.enableCollisionDetection=false;
  scene.screenSpaceCameraController.tiltEventTypes=[C.CameraEventType.RIGHT_DRAG,C.CameraEventType.PINCH,{eventType:C.CameraEventType.LEFT_DRAG,modifier:C.KeyboardEventModifier.CTRL}];
  scene.screenSpaceCameraController.zoomEventTypes=[C.CameraEventType.WHEEL,C.CameraEventType.PINCH];
  viewer.resolutionScale=mobile?Math.min(devicePixelRatio,1.25):Math.min(devicePixelRatio,1.5);
  viewer.creditDisplay.addStaticCredit(new C.Credit('© <a href="https://www.openstreetmap.org/copyright" target="_blank">OpenStreetMap contributors · ODbL</a> | Buildings: Overture Maps / East Asian Buildings (CC BY 4.0) | Terrain: Mapzen / USGS SRTM | CesiumJS',true));
  const matrix=C.Transforms.eastNorthUpToFixedFrame(C.Cartesian3.fromDegrees(...manifest.origin));
  const center=C.Cartesian3.fromDegrees(manifest.origin[0],manifest.origin[1],38);
  const bs=new C.BoundingSphere(center,1720);
  const layerModels={};
  const names={buildings:'建筑体块',roads:'道路与步道',water:'湖泊与水系',green:'绿地与植被',sports:'运动场地',public:'广场与公共空间',trees:'植被占位',boundary:'校园边界'};
  const colors={buildings:'#edf1ed',roads:'#bcc5c5',water:'#569ebf',green:'#729d6f',sports:'#649b86',public:'#d1d6d2',trees:'#497753',boundary:'#226b58'};
  for(const [key,name] of Object.entries(names)){
   const label=document.createElement('label');label.className='layer-row';label.innerHTML=`<span class="layer-color" style="background:${colors[key]}"></span><span>${name}</span><input type="checkbox" checked aria-label="显示${name}" data-layer="${key}">`;
   label.querySelector('input').addEventListener('change',e=>{for(const m of layerModels[key]||[])m.show=e.target.checked;scene.requestRender()});$('layerControls').append(label);
  }
  let currentMode='oblique';
  function setView(mode,duration=1){currentMode=mode;window.campusQA.mode=mode;const pitch=mode==='top'?-Math.PI/2:C.Math.toRadians(-45);const heading=mode==='top'?0:C.Math.toRadians(-20);
   // Offset the camera target to leave a clear margin for the desktop layer panel.
   const target=mobile?bs:new C.BoundingSphere(C.Cartesian3.fromDegrees(manifest.origin[0]-.0024,manifest.origin[1],35),1850);
   viewer.camera.flyToBoundingSphere(target,{duration,offset:new C.HeadingPitchRange(heading,pitch,mobile?6100:4200)});
   $('oblique').classList.toggle('active',mode==='oblique');$('top').classList.toggle('active',mode==='top');
  }
  $('oblique').onclick=()=>setView('oblique');$('top').onclick=()=>setView('top');$('home').onclick=()=>setView(currentMode);
  $('north').onclick=()=>{const cart=viewer.camera.positionCartographic;viewer.camera.flyTo({destination:C.Cartesian3.fromRadians(cart.longitude,cart.latitude,cart.height),orientation:{heading:0,pitch:viewer.camera.pitch,roll:0},duration:.6})};
  $('zoomIn').onclick=()=>{viewer.camera.zoomIn(Math.max(80,viewer.camera.positionCartographic.height*.25));scene.requestRender()};
  $('zoomOut').onclick=()=>{viewer.camera.zoomOut(Math.max(80,viewer.camera.positionCartographic.height*.3));scene.requestRender()};
  $('collapseButton').onclick=()=>{const b=$('panelBody'),collapsed=!b.hidden;b.hidden=collapsed;$('collapseButton').textContent=collapsed?'+':'−';$('collapseButton').ariaLabel=collapsed?'展开图层面板':'折叠图层面板';document.querySelector('.control-panel').classList.toggle('panel-collapsed',collapsed)};
  const heightKnown=s.height_sources.osm_height||0,levelEstimated=s.height_sources.levels_estimate||0;
  $('reportContent').innerHTML=`<div class="dialog-stat"><div><b>${s.buildings} / ${s.buildings}</b><span>已获轮廓建模完成</span></div><div><b>${s.boundary_area_ratio_to_official_percent}%</b><span>OSM / 官网面积比</span></div></div><p>本版保留 ${manifest.integration.baseline_osm_buildings} 个 OSM 轮廓，新增 ${manifest.integration.overture_added} 个 Overture 公开轮廓；新增数据可能为影像提取屋顶轮廓，未逐栋实测核验。</p><p><strong>已获取轮廓建模率 100% 不代表真实建筑覆盖率 100%。</strong>缺少学校完整建筑清单，真实覆盖率暂不可计算。</p><p>OSM 三个地块合计 ${(s.osm_boundary_area_m2/1e6).toFixed(3)} km²；官网五山校部面积为 4395 亩（2.930 km²）。面积差约 ${((s.official_area_m2-s.osm_boundary_area_m2)/1e6).toFixed(3)} km²，缺失地块位置尚未核实，未虚构补齐。</p><ul><li>${heightKnown} 栋有 OSM 高度标签；${levelEstimated} 栋按楼层估算；其余 ${s.buildings-heightKnown-levelEstimated} 栋按建筑类型估算。</li><li>已生成 ${s.roads} 段道路、${s.water} 片水域、${s.green} 片绿地、${s.sports} 处运动场。</li><li>地形使用约 30 m 的公开 DEM，EGM96 转 WGS84 椭球高；不具备测绘精度。</li><li>${s.unverified_buildings_outside_boundary} 个边界外建筑对象单独保存，校园归属待核实。</li></ul><p>来源：<a href="https://www.scau.edu.cn/17991/list.htm" target="_blank" rel="noopener">学校官方校园地图</a>（仅核查）、<a href="https://docs.overturemaps.org/guides/buildings/" target="_blank" rel="noopener">Overture Maps（ODbL）</a>、<a href="https://www.openstreetmap.org/relation/12384400" target="_blank" rel="noopener">OSM 校园边界</a>、<a href="https://registry.opendata.aws/terrain-tiles/" target="_blank" rel="noopener">Mapzen Terrain Tiles</a>。</p>`;
  $('reportButton').onclick=$('coverageButton').onclick=()=>$('report').showModal();$('closeReport').onclick=()=>$('report').close();$('report').onclick=e=>{if(e.target===$('report')){const r=$('report').getBoundingClientRect();if(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom)$('report').close()}};
  let completed=0; const total=manifest.tilesets.length;
  const bodyLight=C.Cartesian3.normalize(C.Matrix4.multiplyByPointAsVector(matrix,new C.Cartesian3(-.5,-.35,1),new C.Cartesian3()),new C.Cartesian3());
  const bodyShader=new C.CustomShader({lightingModel:C.LightingModel.UNLIT,uniforms:{u_lightWC:{type:C.UniformType.VEC3,value:bodyLight}},fragmentShaderText:'void fragmentMain(FragmentInput fsInput, inout czm_modelMaterial material) { vec3 n = normalize(czm_inverseViewRotation * fsInput.attributes.normalEC); float light = max(dot(n, u_lightWC), 0.0); material.diffuse = vec3(0.90, 0.92, 0.91) * (0.45 + 0.55 * light); }'});
  const whiteModelShader=new C.CustomShader({lightingModel:C.LightingModel.UNLIT,uniforms:{u_lightWC:{type:C.UniformType.VEC3,value:bodyLight}},fragmentShaderText:'void fragmentMain(FragmentInput fsInput, inout czm_modelMaterial material) { vec3 n = normalize(czm_inverseViewRotation * fsInput.attributes.normalEC); float light = max(dot(n, u_lightWC), 0.0); material.diffuse *= 0.54 + 0.46 * light; }'});
  setView('oblique',0);
  await Promise.all(manifest.tilesets.map(async l=>{
   const isBlender=l.layer==='buildings'&&Boolean(blenderCampus);
   const url=isBlender?'blender-assets/tileset.json':l.url;
   const tileset=await C.Cesium3DTileset.fromUrl(url,{
    maximumScreenSpaceError:mobile?10:4,cacheBytes:mobile?8*1024*1024:32*1024*1024,
    maximumCacheOverflowBytes:mobile?4*1024*1024:16*1024*1024,
    dynamicScreenSpaceError:false,foveatedScreenSpaceError:true,foveatedTimeDelay:.15,
    modelUpAxis:C.Axis.Y,modelForwardAxis:C.Axis.X,
    shadows:C.ShadowMode.DISABLED,customShader:l.layer==='buildings'?(isBlender?whiteModelShader:bodyShader):undefined,
    ...(isBlender?{featureIdLabel:'building'}:{}),
    imageBasedLighting:new C.ImageBasedLighting({imageBasedLightingFactor:new C.Cartesian2(.45,0)})
   });
   tileset.tileLoad.addEventListener(tile=>{
    const url=tile.content?.url||tile.content?._url||tile._contentResource?.url||'';
    window.campusQA.tileLoads.push({layer:l.layer,url});scene.requestRender();
   });
   tileset.tileFailed.addEventListener(e=>{window.campusQA.tileFailures.push(e);errors.push(e.message||String(e));console.error('Tile failed',e)});
   scene.primitives.add(tileset);window.campusTilesets[l.layer]=tileset;layerModels[l.layer]=[tileset];
   tileset.show=document.querySelector(`[data-layer="${l.layer}"]`)?.checked??true;
   window.campusQA.loadedLayers.push(l.layer);completed++;$('progressBar').style.width=`${completed/total*100}%`;
   $('loadingText').textContent=`正在调度校园瓦片 ${completed} / ${total}`;scene.requestRender();
  }));
  if(blenderCampus)window.attachBlenderCampus(viewer,window.campusTilesets.buildings,blenderCampus);
  const initTime=performance.now();
  await new Promise((resolve,reject)=>{const check=()=>{scene.requestRender();if(errors.length){reject(Error(errors.join('; ')));return;}if(Object.values(window.campusTilesets).every(t=>t.allTilesLoaded)&&window.campusQA.tileLoads.length>0){resolve();return;}if(performance.now()-initTime>90000){reject(Error('首屏瓦片加载超时'));return;}setTimeout(check,150)};check()});
  const updateQA=()=>{window.campusQA.selected=Object.fromEntries(Object.entries(window.campusTilesets).map(([k,t])=>[k,(t._selectedTiles||[]).map(x=>x._contentResource?.url||'')]));window.campusQA.geometryMemoryBytes=Object.values(window.campusTilesets).reduce((n,t)=>n+t.totalMemoryUsageInBytes,0)};
  scene.postRender.addEventListener(updateQA);
  // Tree LOD: vegetation placeholders are hidden at long range; true polygons remain visible.
  scene.preRender.addEventListener(()=>{const range=C.Cartesian3.distance(viewer.camera.positionWC,center);const checked=document.querySelector('[data-layer="trees"]').checked;for(const m of layerModels.trees||[])m.show=checked&&range<9000;document.querySelector('.north-arrow').style.transform=`rotate(${-viewer.camera.heading}rad)`;const w=scene.canvas.clientWidth,h=scene.canvas.clientHeight,p1=viewer.camera.getPickRay(new C.Cartesian2(w*.75,h*.75)),p2=viewer.camera.getPickRay(new C.Cartesian2(w*.75+100,h*.75));const plane=C.Plane.fromPointNormal(center,C.Cartesian3.normalize(center,new C.Cartesian3()));const a=C.IntersectionTests.rayPlane(p1,plane),b=C.IntersectionTests.rayPlane(p2,plane);if(a&&b){const metres=C.Cartesian3.distance(a,b);const el=document.querySelector('.scale-line');el.textContent=metres>=1000?(metres/1000).toFixed(1)+' km':Math.round(metres/10)*10+' m'}});
  scene.renderError.addEventListener((scene,error)=>fail(error));
  const count=blenderCampus?.building_count??s.buildings;
  $('statusText').textContent=`${count} 栋建筑 · 自动 LOD`;$('loading').style.opacity=0;setTimeout(()=>$('loading').style.display='none',450);
  window.campusQA.ready=true;window.campusQA.primitiveCount=scene.primitives.length;window.campusQA.buildings=count;window.campusQA.triangles=s.triangles_full_scene;window.campusQA.tileStreaming=true;window.campusQA.buildingCells=manifest.integration.building_cells;window.campusQA.buildingEngine=blenderCampus?'Blender 5.3.0':'阶段二基线';
  if(mobile)$('collapseButton').click();scene.requestRender();
 }catch(e){fail(e)}
})();
