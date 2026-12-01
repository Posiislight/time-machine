import { route, start } from './router.js';
import { init } from './shell.js';
import { gallery } from './screens/gallery.js';
import { sessionsScreen } from './screens/sessions.js';
import { demoScreen } from './screens/demo.js';
import { workspaceScreen } from './screens/workspace.js';

init(document.getElementById('top'));
route('/sessions', sessionsScreen);
route('/demo', demoScreen);
route('/s/:id', workspaceScreen);
route('/_components', () => gallery());
start(document.getElementById('view'), '/sessions');
