import { route, start } from './router.js';
import { init } from './shell.js';
import { gallery } from './screens/gallery.js';

init(document.getElementById('top'));
route('/_components', () => gallery());
start(document.getElementById('view'), '/_components');
