import {readFileSync,writeFileSync} from 'node:fs'
writeFileSync('static/style.css',['style.css','discover.css'].map(f=>readFileSync(f,'utf8')).join('\n'))
