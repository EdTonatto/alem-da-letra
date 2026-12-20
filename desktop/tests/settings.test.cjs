"use strict";
const test=require("node:test"),assert=require("node:assert/strict"),fs=require("node:fs"),os=require("node:os"),path=require("node:path");
const {validateSettings,readSettings,writeSettings,importData}=require("../settings.cjs");
test("validated credentials round-trip through encrypted storage adapter",()=>{
  const home=fs.mkdtempSync(path.join(os.tmpdir(),"studio-test-"));
  const storage={isEncryptionAvailable:()=>true,encryptString:s=>Buffer.from(s).reverse(),decryptString:b=>Buffer.from(b).reverse().toString()};
  try{
    assert.deepEqual(validateSettings({HEYGEN_API_KEY:"test-secret",arbitrary:"no",OPENAI_MODEL:""}),{HEYGEN_API_KEY:"test-secret"});
    assert.throws(()=>validateSettings({OPENAI_API_KEY:"bad\nkey"}));
    writeSettings(home,storage,{HEYGEN_API_KEY:"test-secret",OPENAI_MODEL:"test-model"});
    assert.deepEqual(readSettings(home,storage),{HEYGEN_API_KEY:"test-secret",OPENAI_MODEL:"test-model"});
  }finally{fs.rmSync(home,{recursive:true,force:true});}
});
test("legacy import copies project data and keeps original and current backup",()=>{
  const temp=fs.mkdtempSync(path.join(os.tmpdir(),"studio-import-"));
  try{
    const source=path.join(temp,"legacy"),home=path.join(temp,"desktop");
    fs.mkdirSync(path.join(source,"data"),{recursive:true});fs.mkdirSync(path.join(home,"data"),{recursive:true});
    fs.writeFileSync(path.join(source,"run.py"),"");fs.writeFileSync(path.join(source,"data","history.sqlite3"),"old");fs.writeFileSync(path.join(home,"data","history.sqlite3"),"empty");
    const backup=importData(source,home);
    assert.equal(fs.readFileSync(path.join(home,"data","history.sqlite3"),"utf8"),"old");
    assert.equal(fs.readFileSync(path.join(source,"data","history.sqlite3"),"utf8"),"old");
    assert.equal(fs.readFileSync(path.join(backup,"history.sqlite3"),"utf8"),"empty");
  }finally{fs.rmSync(temp,{recursive:true,force:true});}
});
