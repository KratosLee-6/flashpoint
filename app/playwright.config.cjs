const {defineConfig}=require('@playwright/test');
module.exports=defineConfig({
  testDir:'./tests/ui',workers:1,fullyParallel:false,
  reporter:[['list'],['html',{open:'never'}]],
  use:{baseURL:'http://127.0.0.1:4329',browserName:'chromium',channel:process.env.SPARK_BROWSER_CHANNEL||undefined,viewport:{width:1440,height:1000},trace:'retain-on-failure'},
  webServer:{command:'node tests/ui/server.cjs',url:'http://127.0.0.1:4329',reuseExistingServer:false}
});
