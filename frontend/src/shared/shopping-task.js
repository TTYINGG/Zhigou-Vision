import '../../../wxapp/utils/shopping-task-core.js';
import { api } from './api';
export const taskCore=window.ShoppingTask;
// api() already adds /api; the mini-program transport receives the full prefix.
export const taskClient=taskCore.createClient((path,options)=>api(path.slice(4),options));
export const taskRequest=(path,options)=>api(path.slice(4),options);
export const taskStorage={
  get(key){try{return JSON.parse(localStorage.getItem(key));}catch{return null;}},
  set(key,value){localStorage.setItem(key,JSON.stringify(value));},
  remove(key){localStorage.removeItem(key);},
};
