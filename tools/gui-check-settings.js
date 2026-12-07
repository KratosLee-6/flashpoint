// 导出备份 → 重置工作区 → 导入备份，全部走桌面界面的真实点击。
(async () => {
  const wait = ms => new Promise(r => setTimeout(r, ms));
  const log = [];
  const viewText = () => document.querySelector('#view').textContent;

  // 数据与偏好页
  document.querySelector('[data-nav="settings"]').click();
  await wait(600);
  log.push('设置页: ' + document.querySelector('#view-name').textContent);
  log.push('重置前有验收记录: ' + viewText().includes('重置前的记录'));
  log.push('导出按钮: ' + Boolean([...document.querySelectorAll('button')].find(b => b.dataset && b.dataset.action === 'export')));
  log.push('重置按钮: ' + Boolean([...document.querySelectorAll('button')].find(b => b.dataset && b.dataset.action === 'reset')));
  log.push('导入按钮: ' + Boolean([...document.querySelectorAll('button')].find(b => b.dataset && b.dataset.action === 'import')));
  log.push('文件输入: ' + Boolean(document.querySelector('#restore-file')));
  return JSON.stringify({ log });
})()
