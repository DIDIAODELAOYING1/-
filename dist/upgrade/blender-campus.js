'use strict';

window.loadBlenderCampusIndex = async function () {
  if (new URLSearchParams(location.search).has('legacy')) return null;
  const response = await fetch('blender-assets/index.json');
  if (response.status === 404) return null;
  if (!response.ok) throw new Error(`Blender 建筑索引 HTTP ${response.status}`);
  const index = await response.json();
  if (index.records.length !== index.building_count) throw new Error('Blender 建筑索引条数不一致');
  return index;
};

window.attachBlenderCampus = function (viewer, tileset, index) {
  const C = Cesium;
  const records = new Map(index.records.map(row => [row.building_id, row]));
  const scene = viewer.scene;
  const lookup = document.createElement('button');
  lookup.type = 'button';
  lookup.id = 'findBuilding';
  lookup.title = '查找建筑';
  lookup.setAttribute('aria-label', lookup.title);
  lookup.innerHTML = '<svg aria-hidden="true" viewBox="0 0 24 24"><circle cx="10.5" cy="10.5" r="5.5" fill="none"></circle><path d="m15 15 4 4"></path></svg>';
  document.getElementById('home').after(lookup);

  const search = document.createElement('dialog');
  search.className = 'building-search';
  search.setAttribute('aria-labelledby', 'buildingSearchHeading');
  search.innerHTML = `
    <div class="building-card-heading"><h2 id="buildingSearchHeading">查找建筑</h2>
    <button type="button" class="building-close" aria-label="关闭查找">×</button></div>
    <label for="buildingQuery">建筑名称或建筑 ID</label>
    <input id="buildingQuery" type="search" placeholder="例如 第三教学楼" autocomplete="off">
    <p id="buildingSearchStatus" aria-live="polite"></p><ul id="buildingResults"></ul>`;
  document.body.append(search);
  const searchBox = search.querySelector('input');
  const searchStatus = search.querySelector('#buildingSearchStatus');
  const matches = search.querySelector('ul');

  const panel = document.createElement('aside');
  panel.className = 'building-details';
  panel.setAttribute('aria-label', '建筑详情');
  panel.hidden = true;
  panel.innerHTML = `
    <div class="building-card-heading"><h2 id="selectedBuildingName"></h2>
    <button type="button" class="building-close" aria-label="清除建筑选择">×</button></div>
    <dl></dl><div class="building-detail-actions"><button type="button" id="focusBuilding">近距离查看</button>
    <a id="buildingSource" target="_blank" rel="noopener">来源</a></div>`;
  document.querySelector('main').append(panel);

  const highlights = new Set();
  const tileSelections = new WeakMap();
  const highlight = C.Color.fromCssColorString('#67b690');
  let selected;
  let revision = 0;
  let state = {selectedId: null, lastPickedId: null, highlightedFeatures: 0};
  window.blenderCampusState = state;

  function clearHighlights() {
    for (const feature of highlights) feature.color = C.Color.WHITE;
    highlights.clear();
    state.highlightedFeatures = 0;
    revision++;
  }

  function applyHighlight(tile) {
    const content = tile.content;
    if (!selected || !content?.featuresLength || tileSelections.get(tile) === revision) return;
    tileSelections.set(tile, revision);
    for (let i = 0; i < content.featuresLength; i++) {
      const feature = content.getFeature(i);
      if (feature.getProperty('buildingId') === selected.building_id) {
        feature.color = highlight;
        highlights.add(feature);
        state.highlightedFeatures = highlights.size;
        break;
      }
    }
  }
  tileset.tileVisible.addEventListener(applyHighlight);
  tileset.tileUnload.addEventListener(tile => {
    tileSelections.delete(tile);
    if (tile.content?.featuresLength) {
      for (const feature of highlights) if (feature.content === tile.content) highlights.delete(feature);
    }
    state.highlightedFeatures = highlights.size;
  });

  function focus(row) {
    const layer = document.querySelector('[data-layer="buildings"]');
    if (!layer.checked) {
      layer.checked = true;
      layer.dispatchEvent(new Event('change'));
    }
    const center = C.Cartesian3.fromDegrees(...row.coordinates, row.roof_ellipsoid_m);
    const radius = Math.max(12, Math.sqrt(row.footprint_area_m2) / 1.15);
    viewer.camera.flyToBoundingSphere(new C.BoundingSphere(center, radius), {
      duration: 0.85, offset: new C.HeadingPitchRange(C.Math.toRadians(-25), C.Math.toRadians(-36),
        Math.max(145, radius * (innerWidth < 760 ? 5.0 : 4.0)))
    });
  }

  function select(row, fly = false) {
    clearHighlights();
    selected = row;
    state.selectedId = row?.building_id ?? null;
    panel.hidden = !row;
    if (row) {
      panel.querySelector('h2').textContent = row.name || '未标注名称的建筑';
      const list = panel.querySelector('dl');
      list.replaceChildren();
      const labels = [['建筑 ID', row.building_id], ['类别', row.category || '未知'],
        ['建筑高度', row.height_m == null ? '未知' : `${row.height_m} 米`],
        ['可信程度', `${row.height_class} · ${row.height_confidence}`]];
      if (row.floors != null) labels.push(['来源层数', `${row.floors} 层`]);
      for (const [label, value] of labels) {
        const key = document.createElement('dt');
        const text = document.createElement('dd');
        key.textContent = label;
        text.textContent = value;
        list.append(key, text);
      }
      const source = panel.querySelector('a');
      source.href = row.source_url;
      source.textContent = row.dataset + ' 来源';
      if (fly) focus(row);
    }
    scene.requestRender();
  }

  const handler = new C.ScreenSpaceEventHandler(scene.canvas);
  handler.setInputAction(event => {
    const feature = scene.pick(event.position);
    if (feature?.primitive !== tileset) return;
    const row = records.get(feature.getProperty('buildingId'));
    if (row) {
      state.lastPickedId = row.building_id;
      select(row);
    }
  }, C.ScreenSpaceEventType.LEFT_CLICK);
  panel.querySelector('.building-close').onclick = () => select(undefined);
  panel.querySelector('#focusBuilding').onclick = () => selected && focus(selected);
  search.querySelector('.building-close').onclick = () => search.close();

  function updateSearch() {
    const term = searchBox.value.trim().toLocaleLowerCase('zh-CN');
    matches.replaceChildren();
    if (!term) {
      searchStatus.textContent = `可查询 ${index.building_count} 栋已建模建筑。`;
      return;
    }
    const hits = index.records.filter(row => row.building_id.toLocaleLowerCase('zh-CN').includes(term)
      || row.name.toLocaleLowerCase('zh-CN').includes(term));
    searchStatus.textContent = hits.length ? `找到 ${hits.length} 栋建筑` : '未找到匹配建筑';
    if (hits.length > 24) searchStatus.textContent += '，显示前 24 栋。';
    for (const row of hits.slice(0, 24)) {
      const item = document.createElement('li');
      const button = document.createElement('button');
      const name = document.createElement('strong');
      const id = document.createElement('small');
      name.textContent = row.name || '未标注名称的建筑';
      id.textContent = row.building_id;
      button.type = 'button';
      button.append(name, id);
      button.onclick = () => {
        search.close();
        select(row, true);
      };
      item.append(button);
      matches.append(item);
    }
  }
  searchBox.addEventListener('input', updateSearch);
  lookup.onclick = () => {
    updateSearch();
    search.showModal();
    searchBox.focus();
  };
};
