import fs from 'node:fs/promises';
import { createRequire } from 'node:module';
import { pathToFileURL } from 'node:url';
import path from 'node:path';
const root=process.cwd();
const require=createRequire(path.join(root,'.analysis-cache','package.json'));
const {Workbook,SpreadsheetFile}=await import(pathToFileURL(require.resolve('@oai/artifact-tool')).href);
const [auditDir,analysisDir,outPath]=process.argv.slice(2);
if (!auditDir||!analysisDir||!outPath) throw new Error('Usage: node scripts/analiz/build_analysis_workbook.mjs AUDIT ANALYSIS OUTPUT.xlsx');
try {await fs.access(outPath); throw new Error('Output already exists');} catch(e) {if(e.code!=='ENOENT') throw e;}
function parseSimple(csv){return csv.trim().split(/\r?\n/).map(r=>r.split(','));}
const run=parseSimple(await fs.readFile(path.join(auditDir,'runs.csv'),'utf8'));
const groups=parseSimple(await fs.readFile(path.join(analysisDir,'group-summary.csv'),'utf8'));
console.log('inputs read');const wb=Workbook.create();const summary=wb.worksheets.add('Grup özeti');const detail=wb.worksheets.add('Koşular');const method=wb.worksheets.add('Yöntem');
for(const s of [summary,detail,method]){s.showGridLines=false;s.getRange('A1:L190').format.font={name:'Arial',size:10};s.getRange('A:A').format.columnWidth=3;}
console.log('base formatted');summary.getRange('B2').values=[['Deney grupları — denetlenmiş sonuçlar']]; summary.getRange('B2').format.font={name:'Arial',size:14,bold:true};
summary.getRange('B3').values=[['180 koşu · 90 s başlangıç / 270 s enjeksiyon sonrası']];
const gh=['Yapı','Araç','n','SLI %','Pod Ready (s)','Hatalı istek','Aylık bütçe %'];
summary.getRange('B5:H5').values=[gh]; const gv=groups.slice(1).map(r=>r.map((x,i)=>i<2?x:Number(x)));
summary.getRangeByIndexes(5,1,gv.length,7).values=gv;summary.getRange('E6:H11').setNumberFormat('0.0000');
summary.getRange('B13').values=[['Kaynak: runs.csv (denetim klasörü); değerler hesaplanan grup ortalamalarıdır.']];
summary.getRange('B14').values=[['Aylık bütçe % varsayımsal 648.000 hata üzerinden; gözlenmiş aylık tüketim değildir.']];
summary.getRange('B5:H5').format={fill:'#31566D',font:{name:'Arial',size:10,bold:true,color:'#FFFFFF'}};
summary.getRange('B:B').format.columnWidth=12;summary.getRange('C:C').format.columnWidth=15;summary.getRange('D:H').format.columnWidth=18;
const hdr=['Sıra','Koşu kimliği','Yapı','Araç','Tekrar','Başlangıç SLI','Sonrası SLI','Hatalı istek','İstek sayısı','Pod Ready s','Bütçe %'];
console.log('summary built');detail.getRange('B2').values=[['Denetlenmiş koşular']]; detail.getRange('B2').format.font={name:'Arial',size:14,bold:true};detail.getRange('B4:L4').values=[hdr];
const values=run.slice(1).map(r=>r.map((x,i)=>[1,2,3].includes(i)?x:Number(x)));
detail.getRangeByIndexes(4,1,values.length,11).values=values;detail.getRange('B4:L4').format={fill:'#31566D',font:{name:'Arial',size:10,bold:true,color:'#FFFFFF'}};detail.getRange('B:B').format.columnWidth=9;detail.getRange('C:C').format.columnWidth=35;detail.getRange('D:L').format.columnWidth=16;detail.getRange('G5:H184').setNumberFormat('0.000000');detail.getRange('L5:L184').setNumberFormat('0.000000');detail.freezePanes.freezeRows(4);
console.log('detail built');method.getRange('B2').values=[['Ölçüm tanımları']]; method.getRange('B2').format.font={name:'Arial',size:14,bold:true};method.getRange('B4:C8').values=[['Alan','Tanım'],['Servis SLI','HTTP 200 ve boş olmayan JSON listesi, başarılı istekler / tüm istekler'],['Pod Ready','Yeni pod Ready zamanı eksi enjeksiyon zamanı; servis MTTR değildir'],['Hata bütçesi','%99,5 SLO; 50 istek/s; 30 gün; 648.000 hatalı istek'],['Kaynak','runs.csv (denetim klasörü); ayrıntı docs/METODOLOJI.md']];method.getRange('B4:C4').format={fill:'#31566D',font:{name:'Arial',size:10,bold:true,color:'#FFFFFF'}};method.getRange('B:B').format.columnWidth=22;method.getRange('C:C').format.columnWidth=90;
console.log('method built');wb.recalculate();console.log('recalculated');
const file=await SpreadsheetFile.exportXlsx(wb);await file.save(outPath);console.log('Created',outPath);
