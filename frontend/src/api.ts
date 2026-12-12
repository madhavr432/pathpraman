// V2 API contract: docs/openapi.json. Token stays in memory.
export type Row = Record<string, unknown>;
export type Health = {status:string;api_version:string;auth_configured:boolean;demo_mode:boolean};
export type AuthUser = {email:string;full_name:string;role:string};
export type AuthResponse = {access_token:string;token_type:string;user:AuthUser};
export type Run = Row & {run_id:string};
export type DprFile = Row & {file_id:string};
export type Finding = Row & {finding_id:string;review_status:string};
export type Job = Row & {job_id:string;status:string};
export const runPath = (id:string) => '/api/runs/'+encodeURIComponent(id);
export class Api {
  constructor(private token:string) {}
  async response(path:string, init:RequestInit={}):Promise<Response>{
    const headers=new Headers(init.headers);
    if(this.token) headers.set('Authorization','Bearer '+this.token);
    if(typeof init.body==='string') headers.set('Content-Type','application/json');
    const response=await fetch(path,{...init,headers,cache:'no-store'});
    if(!response.ok){
      let detail='API request failed (HTTP '+response.status+'). Check authorization, input or service status.';
      try{const data=await response.json() as {detail?:string};if(data?.detail)detail=data.detail;}catch{}
      throw new Error(detail);
    }
    return response;
  }
  async json<T>(path:string,init:RequestInit={}):Promise<T>{return (await this.response(path,init)).json() as Promise<T>;}
  health(){return this.json<Health>('/health');}
  signup(email:string,password:string,fullName=''){return this.json<AuthResponse>('/api/auth/signup',{method:'POST',body:JSON.stringify({email,password,full_name:fullName})});}
  login(email:string,password:string){return this.json<AuthResponse>('/api/auth/login',{method:'POST',body:JSON.stringify({email,password})});}
  runs(){return this.json<Run[]>('/api/runs');}
  create(name:string,mode:string){return this.json<Run>('/api/runs',{method:'POST',body:JSON.stringify({project_name:name,package_mode:mode})});}
  files(id:string){return this.json<DprFile[]>(runPath(id)+'/files');}
  upload(id:string,file:File){const data=new FormData();data.append('file',file);return this.json<Row>(runPath(id)+'/uploads',{method:'POST',body:data});}
  start(id:string,files:string[]){return this.json<Job>(runPath(id)+'/jobs/pipeline',{method:'POST',body:JSON.stringify({file_ids:files,ocr:true,semantic:true,max_passages:25})});}
  job(id:string,job:string){return this.json<Job>(runPath(id)+'/jobs/'+encodeURIComponent(job));}
  comparisons(id:string){return this.json<Row[]>(runPath(id)+'/comparisons');}
  findings(id:string,offset:number){return this.json<Finding[]>(runPath(id)+'/findings?limit=50&offset='+offset);}
  decide(id:string,finding:string,decision:string,comment:string){return this.json<Row>('/api/findings/'+encodeURIComponent(finding)+'/decision',{method:'PATCH',body:JSON.stringify({run_id:id,decision,comment})});}
  search(id:string,query:string){return this.json<unknown>(runPath(id)+'/semantic/search',{method:'POST',body:JSON.stringify({query,top_k:5})});}
  async download(path:string,name:string){const blob=await (await this.response(path)).blob();const url=URL.createObjectURL(blob);const a=document.createElement('a');a.href=url;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);}
}
