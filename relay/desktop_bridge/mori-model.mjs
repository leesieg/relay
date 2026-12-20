// The schema-bound request and independent Pi validation live in Relay.
export async function callMori({decision}, {llm,model,auth},signal){
  const response=await fetch(llm+'/v1/chat/completions',{
    method:'POST',redirect:'error',headers:{...auth,'Content-Type':'application/json'},
    signal:AbortSignal.any([signal,AbortSignal.timeout(45000)]),
    body:JSON.stringify({...decision,model,temperature:0})
  });
  if(!response.ok)throw Error('本机模型未能处理工具请求，HTTP '+response.status);
  const data=await response.json(),choice=data.choices?.[0];
  if(choice?.finish_reason!=='stop'||typeof choice.message?.content!=='string'||choice.message.tool_calls?.length)
    throw Error('模型未完整返回工具参数。');
  return {input:data.usage?.prompt_tokens||0,output:data.usage?.completion_tokens||0,choice:choice.message.content};
}
