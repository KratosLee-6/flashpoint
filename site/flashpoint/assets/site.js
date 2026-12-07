/* AI 闪光点官网共用脚本：页脚备案号、版本号、下载链接注入 */
(function () {
  'use strict';

  function render() {
    var cfg = window.FP_SITE || {};
    var ver = cfg.VERSION || '';
    var pkg = cfg.PACKAGE || {};

    // 版本号徽标
    Array.prototype.forEach.call(document.querySelectorAll('[data-fp-version]'), function (el) {
      el.textContent = ver;
    });

    // 免费额度
    Array.prototype.forEach.call(document.querySelectorAll('[data-fp-quota]'), function (el) {
      el.textContent = (cfg.FREE_QUOTA != null ? cfg.FREE_QUOTA : '—') + ' ' + (cfg.FREE_QUOTA_UNIT || '');
    });

    // 安装包链接与元信息
    Array.prototype.forEach.call(document.querySelectorAll('[data-fp-pkg-file]'), function (el) {
      el.textContent = pkg.file || '';
    });
    Array.prototype.forEach.call(document.querySelectorAll('[data-fp-pkg-size]'), function (el) {
      el.textContent = pkg.size || '';
    });
    Array.prototype.forEach.call(document.querySelectorAll('[data-fp-pkg-href]'), function (el) {
      var f = pkg.file;
      if (f) el.setAttribute('href', (cfg.DOWNLOAD_BASE || '/flashpoint/download/') + f);
    });
    Array.prototype.forEach.call(document.querySelectorAll('[data-fp-sha256]'), function (el) {
      el.textContent = pkg.sha256 || '（生成中）';
    });
    Array.prototype.forEach.call(document.querySelectorAll('[data-fp-sha256-href]'), function (el) {
      var f = pkg.sha256File;
      if (f) el.setAttribute('href', (cfg.DOWNLOAD_BASE || '/flashpoint/download/') + f);
    });

    // 历史版本归档表格
    var arch = cfg.ARCHIVE || [];
    var archBody = document.querySelector('[data-fp-archive-body]');
    if (archBody) {
      if (!arch.length) {
        archBody.innerHTML = '<tr><td colspan="3">暂无历史版本</td></tr>';
      } else {
        archBody.innerHTML = arch.map(function (a) {
          var href = (cfg.DOWNLOAD_BASE || '/flashpoint/download/') + a.file;
          return '<tr>' +
            '<td>' + a.version + '</td>' +
            '<td><a href="' + href + '">' + a.file + '</a></td>' +
            '<td><span class="mono">' + (a.sha256 || '') + '</span></td>' +
            '</tr>';
        }).join('');
      }
    }

    // 页脚备案号：没拿到就不显示这一块，不显示占位符
    Array.prototype.forEach.call(document.querySelectorAll('[data-fp-icp]'), function (el) {
      var no = cfg.ICP_NUMBER;
      if (!no) { el.style.display = 'none'; return; }
      el.innerHTML = '<a href="' + (cfg.ICP_LINK || 'https://beian.miit.gov.cn/') +
        '" target="_blank" rel="noopener noreferrer nofollow">' + no + '</a>';
    });

    // 站点年份
    Array.prototype.forEach.call(document.querySelectorAll('[data-fp-year]'), function (el) {
      el.textContent = new Date().getFullYear();
    });
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', render);
  } else {
    render();
  }
})();
