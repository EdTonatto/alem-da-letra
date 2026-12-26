"use strict";
const fs=require("node:fs");
const path=require("node:path");
const KEYS=["HEYGEN_API_KEY","OPENAI_API_KEY","OPENAI_ADMIN_KEY","OPENAI_MODEL","WHISPER_MODEL","YOUTUBE_ACCESS_TOKEN","YOUTUBE_CLIENT_ID","YOUTUBE_CLIENT_SECRET","YOUTUBE_REFRESH_TOKEN","INSTAGRAM_USER_ID","INSTAGRAM_ACCESS_TOKEN","TIKTOK_ACCESS_TOKEN","STUDIO_SYNC_TOKEN"];
function validateSettings(values){
  if(!values||typeof values!=="object"||Array.isArray(values))throw Error("Configuração inválida.");
  const result={};
  for(const key of KEYS){
    const v=values[key];
    if(v===undefined||v===null||v==="")continue;
    if(typeof v!=="string"||v.length>(/^(YOUTUBE|INSTAGRAM|TIKTOK)_/.test(key)?4096:500)||/[\s"'\x00-\x1f]/.test(v))throw Error("Valor inválido para "+key);
    if(key==="STUDIO_SYNC_TOKEN"&&v.length<32)throw Error("Token Cloud deve ter ao menos 32 caracteres.");
    if(key.endsWith("_MODEL")&&!/^[A-Za-z0-9_.:-]{1,100}$/.test(v))throw Error("Modelo inválido.");
    result[key]=v;
  }
  return result;
}
function readSettings(home,storage){
  const file=path.join(home,"credentials.bin");
  if(!fs.existsSync(file))return {};
  if(!storage.isEncryptionAvailable())throw Error("Não foi possível acessar o armazenamento seguro do Windows.");
  return validateSettings(JSON.parse(storage.decryptString(fs.readFileSync(file))));
}
function writeSettings(home,storage,values){
  if(!storage.isEncryptionAvailable())throw Error("O armazenamento seguro do Windows não está disponível.");
  const file=path.join(home,"credentials.bin"),tmp=file+".tmp";
  fs.writeFileSync(tmp,storage.encryptString(JSON.stringify(validateSettings(values))),{mode:0o600});
  fs.renameSync(tmp,file);
}
function importData(source,home){
  const src=path.join(source,"data"),dest=path.join(home,"data");
  if(!fs.existsSync(path.join(source,"run.py"))||!fs.existsSync(path.join(src,"history.sqlite3")))throw Error("Selecione a pasta do Studio antigo que contém run.py e data.");
  if(path.resolve(src)===path.resolve(dest))throw Error("A origem já é a pasta atual.");
  const staging=path.join(home,"import-"+Date.now()),backup=staging+"-backup";
  try{
    // Do not dereference links into arbitrary external paths.
    fs.cpSync(src,staging,{recursive:true,errorOnExist:true,force:false,filter:p=>!fs.lstatSync(p).isSymbolicLink()});
    if(fs.existsSync(dest))fs.renameSync(dest,backup);
    try{fs.renameSync(staging,dest);}catch(e){if(fs.existsSync(backup))fs.renameSync(backup,dest);throw e;}
    // Keep the previous directory as a recovery backup.
    return backup;
  }finally{if(fs.existsSync(staging))fs.rmSync(staging,{recursive:true,force:true});}
}
module.exports={validateSettings,readSettings,writeSettings,importData,KEYS};
