(function(root, factory) {
  if (typeof module === 'object' && module.exports)
    module.exports = factory(true);
  else
    root.WebeeBlocksInterpreter = factory();
})(typeof self !== 'undefined' ? self : this, function(commonJS) {
  'use strict';

  var SENSOR_DIRECTIONS=['front','back','left','right','up'];
  var MOVE_DIRECTIONS=['forward','back','left','right'];
  var VERTICAL_DIRECTIONS=['up','down'];
  var LIGHT_COLORS=['off','red','green','blue','yellow','white'];
  var COMPARE_OPS=['LT','LTE','GT','GTE','EQ','NEQ'];
  var ARITHMETIC_OPS=['ADD','MINUS','MULTIPLY','DIVIDE'];
  function fail(message){throw new Error('runtime v2: '+message);}
  function studentFail(message,detail){var error=new Error('runtime v2: '+message);error.code='PROGRAM_INVALID';error.studentDetail=detail;throw error;}
  function budgetLimit(){var error=new Error('runtime v2: execution budget exceeded');error.code='EXECUTION_BUDGET_LIMIT';throw error;}
  var SUPERVISED_EXECUTION=Symbol('supervised execution');
  function consumeStep(budget){if(budget!==SUPERVISED_EXECUTION){budget.remaining-=1;if(budget.remaining<0)budgetLimit();}}
  function finite(value,name){var n=Number(value);if(!Number.isFinite(n))fail(name+' must be finite');return n;}
  function numeric(value,name){if(typeof value!=='number'||!Number.isFinite(value))studentFail(name+' must be a finite number','Vérifiez les valeurs utilisées dans le calcul.');return value;}
  function requireMethod(backend,name){if(!backend||typeof backend[name]!=='function')fail('backend is missing '+name+'()');return backend[name].bind(backend);}
  async function hook(options,name,payload){var hooks=options&&options.hooks;if(hooks&&typeof hooks[name]==='function')await hooks[name](payload);}
  function variableRef(variable){if(!variable||typeof variable.id!=='string'||!variable.id||typeof variable.name!=='string'||!variable.name.trim())fail('invalid variable reference');return{id:variable.id,name:variable.name};}
  function cloneSet(source){return new Set(Array.from(source));}
  function environment(){return{values:Object.create(null),names:Object.create(null)};}
  function snapshot(env){var out={};Object.keys(env.values).forEach(function(id){var name=env.names[id];if(name)out[name]=env.values[id];});return out;}
  function context(node,path,role,env,extra){return Object.assign({node:node,path:(path||[]).slice(),role:role,variables:env?snapshot(env):{}},extra||{});}
  function rememberVariable(variables,variable){var ref=variableRef(variable);if(Object.prototype.hasOwnProperty.call(variables,ref.id)&&variables[ref.id]!==ref.name)fail('variable id/name mismatch: '+ref.id);variables[ref.id]=ref.name;return ref;}

  function validateExpression(expression,depth,assigned,variables){
    if(!expression||typeof expression.kind!=='string')fail('invalid expression');
    if(depth>20)studentFail('expression nesting too deep','Le calcul ou la condition contient trop de blocs imbriqués. Décomposez le calcul en plusieurs étapes.');
    switch(expression.kind){
      case 'number':numeric(expression.value,'number');return;
      case 'elapsed_time':if(expression.unit!=='s')fail('unsupported elapsed time unit');return;
      case 'range':if(SENSOR_DIRECTIONS.indexOf(expression.direction)<0||expression.unit!=='m')fail('unsupported range expression');return;
      case 'variable_get':{var ref=rememberVariable(variables,expression.variable);if(!assigned.has(ref.id))studentFail('variable read before assignment: '+ref.name,'La variable « '+ref.name+' » est utilisée avant d’avoir reçu une valeur. Ajoute un bloc « définir '+ref.name+' à… » avant sa première utilisation.');return;}
      case 'arithmetic':if(ARITHMETIC_OPS.indexOf(expression.op)<0)fail('unsupported arithmetic operation '+expression.op);validateExpression(expression.left,depth+1,assigned,variables);validateExpression(expression.right,depth+1,assigned,variables);return;
      case 'compare':if(COMPARE_OPS.indexOf(expression.op)<0)fail('unsupported comparison '+expression.op);validateExpression(expression.left,depth+1,assigned,variables);validateExpression(expression.right,depth+1,assigned,variables);return;
      case 'logic':if(expression.op!=='AND'&&expression.op!=='OR')fail('unsupported logic operation '+expression.op);validateExpression(expression.left,depth+1,assigned,variables);validateExpression(expression.right,depth+1,assigned,variables);return;
      default:fail('unsupported expression kind '+expression.kind);
    }
  }

  function validateMotionOperand(value,name,depth,assigned,variables){
    if(typeof value==='number')finite(value,name);
    else validateExpression(value,depth+1,assigned,variables);
  }
  function motionValueCost(value,cost){return typeof value==='number'?0:cost(value);}
  function motionBounds(options,kind,direction){
    var defaults=kind==='takeoff'?[0.2,1.5]:kind==='vertical'?[0.1,0.8]:[0.01,2.0];
    var limits=options&&options.motionBounds||{};
    var key=kind==='takeoff'?'takeoff.height_m':kind==='vertical'?'vertical.distance_m':'move.distance_m';
    var constraint=limits[key];
    if(constraint)defaults=[Math.max(defaults[0],constraint.min),Math.min(defaults[1],constraint.max)];
    if(kind==='move'){
      var directional=limits[direction==='left'||direction==='right'?'move.lateral.distance_m':'move.forward.distance_m'];
      if(directional)defaults=[Math.max(defaults[0],directional.min),Math.min(defaults[1],directional.max)];
    }
    return defaults;
  }
  async function resolveMotion(value,name,kind,direction,backend,budget,depth,options,path,env){
    var result=typeof value==='number'?value:await evaluate(value,backend,budget,depth+1,options,(path||[]).concat(name),env);
    if(typeof result!=='number'||!Number.isFinite(result))
      studentFail('invalid '+name,'La distance ou altitude calculée est invalide. Vérifiez que le calcul fournit un nombre.');
    var bounds=motionBounds(options,kind,direction);
    // Only the supervised physical run requires exact, not tolerance-expanded,
    // profile bounds. Simulation keeps its existing numerical contract.
    var tolerance=budget===SUPERVISED_EXECUTION&&options.motionBounds?0:1e-10;
    if(result<bounds[0]-tolerance||result>bounds[1]+tolerance)
      studentFail('out-of-bounds '+name+' '+result,'La distance ou altitude calculée ('+result+' m) dépasse les limites de cette activité : de '+bounds[0]+' à '+bounds[1]+' m. Corrigez le calcul.');
    return result;
  }
  function validateSequence(sequence,depth,nested,assigned,variables){
    if(!Array.isArray(sequence))fail('statement sequence must be an array');
    if(depth>20)studentFail('statement nesting too deep','Le programme contient trop de blocs imbriqués. Simplifiez les boucles, conditions ou procédures.');
    sequence.forEach(function(statement){
      if(!statement||typeof statement.kind!=='string')fail('invalid statement');
      if(nested&&(statement.kind==='takeoff'||statement.kind==='land'))fail('takeoff and land are only allowed at top-level boundaries');
      switch(statement.kind){
        case 'takeoff':validateMotionOperand(statement.height_m,'height_m',depth,assigned,variables);break;
        case 'land':break;
        case 'move':if(MOVE_DIRECTIONS.indexOf(String(statement.direction))<0)fail('unsupported move direction '+statement.direction);validateMotionOperand(statement.distance_m,'distance_m',depth,assigned,variables);break;
        case 'vertical':if(VERTICAL_DIRECTIONS.indexOf(String(statement.direction))<0)fail('unsupported vertical direction '+statement.direction);validateMotionOperand(statement.distance_m,'distance_m',depth,assigned,variables);break;
        case 'turn':finite(statement.angle_deg,'angle_deg');break;
        case 'wait':finite(statement.seconds,'seconds');break;
        case 'set_speed':finite(statement.speed_m_s,'speed_m_s');break;
        case 'set_light':if(LIGHT_COLORS.indexOf(String(statement.color))<0)fail('unsupported light color '+statement.color);break;
        case 'set_variable':{var ref=rememberVariable(variables,statement.variable);validateExpression(statement.value,depth+1,assigned,variables);assigned.add(ref.id);break;}
        case 'if':{
          validateExpression(statement.condition,depth+1,assigned,variables);
          var thenAssigned=cloneSet(assigned),elseAssigned=cloneSet(assigned);
          validateSequence(statement.then,depth+1,true,thenAssigned,variables);
          validateSequence(statement.else||[],depth+1,true,elseAssigned,variables);
          Array.from(assigned).forEach(function(id){if(!thenAssigned.has(id)||!elseAssigned.has(id))assigned.delete(id);});
          thenAssigned.forEach(function(id){if(elseAssigned.has(id))assigned.add(id);});
          break;
        }
        case 'while':{
          if(statement.mode!=='WHILE'&&statement.mode!=='UNTIL')fail('unsupported loop mode');
          if(!Number.isInteger(statement.max_iterations)||statement.max_iterations<1||statement.max_iterations>100)fail('loop iteration limit out of bounds');
          validateExpression(statement.condition,depth+1,assigned,variables);
          validateSequence(statement.body,depth+1,true,cloneSet(assigned),variables);
          break; // A conditional loop can execute zero times.
        }
        case 'repeat':{var count=Number(statement.count);if(!Number.isInteger(count)||count<1||count>20)fail('repeat count out of bounds');validateSequence(statement.body,depth+1,true,assigned,variables);break;}
        // Calls contain a bounded compiler expansion, never a runtime name lookup.
        case 'call':{
          if(typeof statement.name!=='string'||!statement.name.trim()||statement.name.length>80)fail('invalid procedure name');
          validateSequence(statement.body,depth+1,true,assigned,variables);break;
        }
        default:fail('unsupported statement kind '+statement.kind);
      }
    });
  }

  function validateProgram(ast){
    if(!ast||ast.version!==1||ast.semantics!=='webeeblocks-ast-v1')fail('unsupported AST envelope');
    if(!Array.isArray(ast.program)||ast.program.length<2)fail('program must contain at least takeoff and land');
    var firstFlight=ast.program.findIndex(function(s){return s&&s.kind!=='set_variable';});
    if(firstFlight<0||ast.program[firstFlight].kind!=='takeoff'||ast.program[ast.program.length-1].kind!=='land')
      fail('program must start with assignments then takeoff and end with land');
    for(var i=0;i<ast.program.length-1;i++)
      if((ast.program[i].kind==='takeoff'&&i!==firstFlight)||ast.program[i].kind==='land')
        fail('takeoff and land are only allowed at top-level boundaries');
    validateSequence(ast.program,0,false,new Set(),Object.create(null));
  }

  // Conservative cost only: no expression evaluation or branch selection.
  // Required by bounded executions, not by the externally supervised worker.
  function validateExecutionBudget(ast,maxSteps){
    validateProgram(ast);
    maxSteps=maxSteps===undefined?1000:maxSteps;
    if(!Number.isInteger(maxSteps)||maxSteps<1||maxSteps>100000)fail('invalid execution budget');
    function expressionCost(node){
      return 1+((node.kind==='arithmetic'||node.kind==='compare'||node.kind==='logic')
        ?expressionCost(node.left)+expressionCost(node.right):0);
    }
    function sequenceCost(sequence){
      var cost=0;
      sequence.forEach(function(node){
        cost+=1;
        if(node.kind==='set_variable')cost+=expressionCost(node.value);
        if(node.kind==='takeoff')cost+=motionValueCost(node.height_m,expressionCost);
        if(node.kind==='move'||node.kind==='vertical')cost+=motionValueCost(node.distance_m,expressionCost);
        if(node.kind==='if')cost+=expressionCost(node.condition)+Math.max(sequenceCost(node.then),sequenceCost(node.else||[]));
        if(node.kind==='while')cost+=(node.max_iterations+1)*expressionCost(node.condition)+node.max_iterations*(1+sequenceCost(node.body));
        if(node.kind==='repeat')cost+=node.count*sequenceCost(node.body);
        if(node.kind==='call')cost+=sequenceCost(node.body);
        if(cost>maxSteps)studentFail('reachable execution exceeds runtime budget before takeoff','Le programme risque d’exécuter trop d’étapes. Réduisez le nombre de répétitions ou simplifiez les boucles et procédures.');
      });
      return cost;
    }
    return sequenceCost(ast.program);
  }

  async function evaluate(expression,backend,budget,depth,options,path,env){
    env=env||environment();
    consumeStep(budget);
    var current=context(expression,path,'expression',env);
    await hook(options,'onNode',current);
    switch(expression.kind){
      case 'number':await hook(options,'beforeStep',current);return numeric(expression.value,'number');
      case 'variable_get':{
        var ref=variableRef(expression.variable);
        await hook(options,'beforeStep',current);
        if(!Object.prototype.hasOwnProperty.call(env.values,ref.id))
          studentFail('variable read before assignment: '+ref.name,'La variable « '+ref.name+' » est utilisée avant d’avoir reçu une valeur. Ajoute un bloc « définir '+ref.name+' à… » avant sa première utilisation.');
        if(env.names[ref.id]&&env.names[ref.id]!==ref.name)
          fail('variable id/name mismatch: '+ref.id);
        return env.values[ref.id];
      }
      case 'elapsed_time':{
        await hook(options,'beforeStep',current);
        var seconds=await requireMethod(backend,'readElapsedTime')();
        if(typeof seconds!=='number'||!Number.isFinite(seconds)||seconds<0)fail('elapsed time must be a finite nonnegative number');
        return seconds;
      }
      case 'range':{
        await hook(options,'beforeStep',current);
        var value=finite(await requireMethod(backend,'readRange')(String(expression.direction)),'range('+expression.direction+')');
        await hook(options,'onSensor',{node:expression,path:(path||[]).slice(),role:'expression',variables:snapshot(env),direction:String(expression.direction),value:value});
        return value;
      }
      case 'arithmetic':{
        var arithmeticLeft=numeric(await evaluate(expression.left,backend,budget,depth+1,options,(path||[]).concat('left'),env),'left arithmetic operand');
        var arithmeticRight=numeric(await evaluate(expression.right,backend,budget,depth+1,options,(path||[]).concat('right'),env),'right arithmetic operand');
        await hook(options,'beforeStep',context(expression,path,'expression',env));
        if(expression.op==='DIVIDE'&&arithmeticRight===0)studentFail('division by zero','Une division par zéro est impossible. Modifiez le diviseur.');
        var arithmeticResult;
        if(expression.op==='ADD')arithmeticResult=arithmeticLeft+arithmeticRight;
        else if(expression.op==='MINUS')arithmeticResult=arithmeticLeft-arithmeticRight;
        else if(expression.op==='MULTIPLY')arithmeticResult=arithmeticLeft*arithmeticRight;
        else arithmeticResult=arithmeticLeft/arithmeticRight;
        if(!Number.isFinite(arithmeticResult))studentFail('arithmetic result must be finite','Le calcul produit une valeur invalide. Vérifiez les nombres utilisés.');
        return arithmeticResult;
      }
      case 'compare':{
        var left=await evaluate(expression.left,backend,budget,depth+1,options,(path||[]).concat('left'),env);
        var right=await evaluate(expression.right,backend,budget,depth+1,options,(path||[]).concat('right'),env);
        await hook(options,'beforeStep',context(expression,path,'expression',env));
        if(expression.op==='LT')return left<right;if(expression.op==='LTE')return left<=right;if(expression.op==='GT')return left>right;if(expression.op==='GTE')return left>=right;if(expression.op==='EQ')return left===right;return left!==right;
      }
      case 'logic':{
        var first=Boolean(await evaluate(expression.left,backend,budget,depth+1,options,(path||[]).concat('left'),env));var second;
        if(expression.op==='AND'){
          if(!first){
            await hook(options,'beforeStep',context(expression,path,'expression',env));
            return false;
          }
          second=Boolean(await evaluate(expression.right,backend,budget,depth+1,options,(path||[]).concat('right'),env));
          await hook(options,'beforeStep',context(expression,path,'expression',env));
          return first&&second;
        }
        if(first){
          await hook(options,'beforeStep',context(expression,path,'expression',env));
          return true;
        }
        second=Boolean(await evaluate(expression.right,backend,budget,depth+1,options,(path||[]).concat('right'),env));
        await hook(options,'beforeStep',context(expression,path,'expression',env));
        return first||second;
      }
    }
  }

  async function executeSequence(sequence,backend,budget,depth,options,prefix,env){
    for(var i=0;i<sequence.length;i++){
      consumeStep(budget);
      var statement=sequence[i],path=(prefix||[]).concat(i),current=context(statement,path,'statement',env);
      await hook(options,'onNode',current);
      switch(statement.kind){
        case 'takeoff':{
          var height=await resolveMotion(statement.height_m,'height_m','takeoff',null,backend,budget,depth,options,path,env);
          await hook(options,'beforeStep',current);await requireMethod(backend,'takeoff')(height);break;
        }
        case 'land':await hook(options,'beforeStep',current);await requireMethod(backend,'land')();break;
        case 'move':{
          var distance=await resolveMotion(statement.distance_m,'distance_m','move',statement.direction,backend,budget,depth,options,path,env);
          await hook(options,'beforeStep',current);await requireMethod(backend,'move')(String(statement.direction),distance);break;
        }
        case 'vertical':{
          var verticalDistance=await resolveMotion(statement.distance_m,'distance_m','vertical',statement.direction,backend,budget,depth,options,path,env);
          await hook(options,'beforeStep',current);await requireMethod(backend,'vertical')(String(statement.direction),verticalDistance);break;
        }
        case 'turn':await hook(options,'beforeStep',current);await requireMethod(backend,'turn')(Number(statement.angle_deg));break;
        case 'wait':await hook(options,'beforeStep',current);await requireMethod(backend,'wait')(Number(statement.seconds));break;
        case 'set_speed':await hook(options,'beforeStep',current);await requireMethod(backend,'setSpeed')(Number(statement.speed_m_s));break;
        case 'set_light':{var lightColor=String(statement.color);await hook(options,'beforeStep',current);await requireMethod(backend,'setLight')(lightColor);await hook(options,'onLight',{node:statement,path:path.slice(),role:'statement',variables:snapshot(env),color:lightColor});break;}
        case 'set_variable':{
          var ref=variableRef(statement.variable),stored=await evaluate(statement.value,backend,budget,depth+1,options,path.concat('value'),env);
          await hook(options,'beforeStep',context(statement,path,'statement',env));env.values[ref.id]=stored;env.names[ref.id]=ref.name;
          await hook(options,'onVariables',{node:statement,path:path.slice(),role:'statement',variables:snapshot(env),variable:ref,values:snapshot(env)});break;
        }
        case 'if':{
          var condition=Boolean(await evaluate(statement.condition,backend,budget,depth+1,options,path.concat('condition'),env));
          await hook(options,'beforeStep',context(statement,path,'statement',env));
          await executeSequence(condition?statement.then:(statement.else||[]),backend,budget,depth+1,options,path.concat(condition?'then':'else'),env);
          break;
        }
        case 'while':{
          var iteration=0;
          for(;;){
            // Each loop re-entry is a fresh Blockly visit. Emit the optional
            // observation hook BEFORE evaluating the next sensor condition,
            // not only after it has already caused effects.
            if(iteration>0)
              await hook(options,'onNode',context(statement,path,'statement',env,{iteration:iteration}));
            var loopCondition=Boolean(await evaluate(statement.condition,backend,budget,depth+1,options,path.concat('condition'),env));
            if(statement.mode==='UNTIL'?loopCondition:!loopCondition)break;
            if(iteration>=statement.max_iterations){
              var loopError=new Error('runtime v2: conditional loop iteration limit exceeded');
              loopError.code='LOOP_ITERATION_LIMIT';
              loopError.studentDetail='La boucle a atteint sa limite de '+statement.max_iterations+
                ' itérations. Vérifiez sa condition et ses déplacements. Réinitialisez la simulation avant de relancer.';
              throw loopError;
            }
            consumeStep(budget);
            await hook(options,'beforeStep',context(statement,path,'statement',env,{iteration:iteration}));
            await executeSequence(statement.body,backend,budget,depth+1,options,path.concat('body'),env);
            iteration+=1;
          }
          break;
        }
        case 'repeat':
          for(var repeat=0;repeat<statement.count;repeat++){
            await hook(options,'beforeStep',context(statement,path,'statement',env,{iteration:repeat}));
            await executeSequence(statement.body,backend,budget,depth+1,options,path.concat('body'),env);
          }
          break;
        case 'call':await hook(options,'beforeStep',current);await executeSequence(statement.body,backend,budget,depth+1,options,path.concat('body'),env);break;
      }
    }
  }

  function containsConditionalLoop(sequence){
    return sequence.some(function(node){
      return node.kind==='while'
        || ((node.kind==='repeat'||node.kind==='call')&&containsConditionalLoop(node.body))
        || (node.kind==='if'&&(containsConditionalLoop(node.then)||containsConditionalLoop(node.else||[])));
    });
  }
  function containsProcedureCall(sequence){
    return sequence.some(function(node){
      return node.kind==='call'
        || (node.body&&containsProcedureCall(node.body))
        || (node.then&&containsProcedureCall(node.then))
        || (node.else&&containsProcedureCall(node.else));
    });
  }
  function containsElapsedTime(sequence){
    function expression(node){return node && (node.kind==='elapsed_time'||expression(node.left)||expression(node.right));}
    return sequence.some(function(node){return expression(node.value)||expression(node.condition)
      || (node.kind==='takeoff'&&expression(node.height_m))
      || ((node.kind==='move'||node.kind==='vertical')&&expression(node.distance_m))
      || (node.body&&containsElapsedTime(node.body))
      || (node.then&&containsElapsedTime(node.then))
      || (node.else&&containsElapsedTime(node.else));});
  }
  function validateBackendCapabilities(ast,backend){
    if(containsElapsedTime(ast.program)
        && !(backend&&backend.capabilities&&backend.capabilities.elapsedSimulationTime===true
             && typeof backend.readElapsedTime==='function'))
      fail('elapsed simulation time unavailable on this backend');
    var conditionalLoops=containsConditionalLoop(ast.program);
    if(conditionalLoops
        && !(backend&&backend.capabilities&&backend.capabilities.conditionalLoops===true))
      fail('conditional loops unavailable on this backend');
    var procedures=containsProcedureCall(ast.program);
    if(procedures
        && !(backend&&backend.capabilities&&backend.capabilities.procedures===true))
      fail('procedures unavailable on this backend');
    return procedures||conditionalLoops;
  }
  async function run(ast,backend,options){
    validateProgram(ast);
    var requiresStaticBudget=validateBackendCapabilities(ast,backend);
    var maxSteps=options&&Number.isInteger(options.maxSteps)?options.maxSteps:1000;
    if(maxSteps<1||maxSteps>100000)
      fail('invalid execution budget');
    if(requiresStaticBudget)
      validateExecutionBudget(ast,maxSteps);
    return executeProgram(ast,backend,options,{remaining:maxSteps});
  }
  // Internal Node worker entry point: only the host with an armed mission
  // owns interruption. Not a browser option or an AST-selected mode.
  async function runSupervised(ast,backend,options){
    validateProgram(ast);
    validateBackendCapabilities(ast,backend);
    return executeProgram(ast,backend,options,SUPERVISED_EXECUTION);
  }
  async function executeProgram(ast,backend,options,budget){
    var env=environment();
    await executeSequence(ast.program,backend,budget,0,options||{},['program'],env);
    return{remainingBudget:budget===SUPERVISED_EXECUTION?null:budget.remaining,variables:snapshot(env)};
  }
  var api={run:run,evaluate:evaluate,validateProgram:validateProgram,validateExecutionBudget:validateExecutionBudget,validateBackendCapabilities:validateBackendCapabilities};
  if(commonJS)api.runSupervised=runSupervised;
  return api;
});
