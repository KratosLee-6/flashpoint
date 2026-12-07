const {defineConfig}=require('@playwright/test');
module.exports=defineConfig({
  testDir:'./tests/fusion',workers:1,fullyParallel:false,
  reporter:[['list'],['html',{open:'never',outputFolder:'playwright-report/fusion'}]],
  use:{baseURL:'http://127.0.0.1:4330',browserName:'chromium',channel:process.env.SPARK_BROWSER_CHANNEL||undefined,viewport:{width:1440,height:1000},trace:'retain-on-failure'},
  webServer:{command:'python tests/fusion/host.py',url:'http://127.0.0.1:4330/app/',reuseExistingServer:false}
});
