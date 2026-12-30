import { HttpContextToken } from '@angular/common/http';

/** The caller renders its own 5xx recovery UI; authentication and crash reporting remain global. */
export const HANDLE_SERVER_ERROR_LOCALLY = new HttpContextToken<boolean>(() => false);

/** The caller itself says why the server refused (403): no toast, and the session is not read again. */
export const HANDLE_REFUSAL_LOCALLY = new HttpContextToken<boolean>(() => false);
