(function(root, factory) {
  if (typeof module === 'object' && module.exports)
    module.exports = factory();
  else
    root.WebeeBlocksSemanticAst = factory();
})(typeof self !== 'undefined' ? self : this, function() {
  'use strict';

  var LIMITS = Object.freeze({height_m:{min:0.2,max:1.5},distance_m:{min:0.01,max:2.0},vertical_m:{min:0.1,max:0.8},wait_s:{min:0.1,max:5.0},speed_m_s:{min:0.1,max:0.6},repeat:{min:1,max:20}});
  var SENSOR_DIRECTIONS = Object.freeze(['front','back','left','right','up']);
  var LIGHT_COLORS = Object.freeze(['off','red','green','blue','yellow','white']);
  var ARITHMETIC_OPS = Object.freeze(['ADD','MINUS','MULTIPLY','DIVIDE']);
  function fail(message){throw new Error('semantic AST: '+message);}
  function studentFail(message,detail,incompleteWorkspace){
    var error=new Error('semantic AST: '+message);error.code='PROGRAM_INVALID';error.studentDetail=detail;
    if(incompleteWorkspace)error.incompleteWorkspace=true;
    throw error;
  }
  function finite(value,name){var n=Number(value);if(!Number.isFinite(n))fail(name+' must be finite');return n;}
  var NUMERIC_LABELS = Object.freeze({height_m:'décoller : hauteur',HEIGHT:'décoller : hauteur',distance_m:'déplacement : distance',DISTANCE:'déplacement : distance',angle_deg:'tourner : angle',wait_s:'attendre : durée',speed_m_s:'vitesse',repeat:'répéter : nombre de répétitions'});
  function bounded(value,name,limits){
    var n=Number(value),label=NUMERIC_LABELS[name];
    if(!label)fail('unknown numeric bound: '+name);
    if(!Number.isFinite(n))studentFail(name+' must be finite','Bloc « '+label+' » : saisissez un nombre valide.');
    if(n<limits.min||n>limits.max)
      studentFail(name+' out of bounds: '+n,'Bloc « '+label+' » : '+n+' est hors limites. Choisissez une valeur de '+limits.min+' à '+limits.max+'.');
    return n;
  }
  function field(block,name){if(!block||typeof block.getFieldValue!=='function')fail('invalid Blockly block');return block.getFieldValue(name);}
  function statementChildren(block,inputName,procedures){
    if(!block||typeof block.getInputTargetBlock!=='function')
      fail('block does not expose statement input '+inputName);
    return compileSequence(block.getInputTargetBlock(inputName),procedures);
  }
  function valueChild(block,inputName){
    if(!block||typeof block.getInputTargetBlock!=='function')
      fail('block does not expose value input '+inputName);
    var child=block.getInputTargetBlock(inputName);
    if(!child){
      // Blockly returns null for both an absent input and an empty socket.
      // Only an existing value connection (Blockly INPUT_VALUE = 1) can
      // be completed by a pupil. A broken block schema is technical.
      var input=typeof block.getInput==='function'&&block.getInput(inputName);
      if(!input||!input.connection||input.connection.type!==1)
        fail('invalid Blockly value socket '+block.type+'.'+inputName);
      var detail=inputName==='HEIGHT'?'Indiquez la hauteur du décollage.':
        inputName==='DISTANCE'?'Indiquez la distance du déplacement.':
        inputName==='TIMES'?'Indiquez un nombre entier de répétitions de '+LIMITS.repeat.min+' à '+LIMITS.repeat.max+'.':
        inputName==='BOOL'||/^IF\d+$/.test(inputName)?'Ajoutez une condition au bloc de contrôle.':
        inputName==='A'||inputName==='B'?'Complétez les deux entrées du calcul ou de la comparaison.':
        inputName==='VALUE'||inputName==='DELTA'?'Indiquez la valeur à affecter ou à ajouter à la variable.':
        'Complétez la valeur manquante dans le bloc.';
      studentFail('missing value input '+inputName,detail,true);
    }
    return compileExpression(child);
  }
  function motionArgument(block,name,limits){
    var value=valueChild(block,name);
    if(value.kind==='number')return bounded(value.value,name,limits);
    return value;
  }
  function variableReference(block){
    if(!block||typeof block.getField!=='function')fail('variable block does not expose VAR field');
    var variableField=block.getField('VAR');
    var model=variableField&&typeof variableField.getVariable==='function'?variableField.getVariable():null;
    if(!model)fail('variable model unavailable');
    var id=typeof model.getId==='function'?String(model.getId()):String(model.id_||'');
    var name=String(model.name||'').trim();
    if(!id)fail('variable id must be non-empty');
    if(!name)fail('variable name must be non-empty');
    return{id:id,name:name};
  }

  function compileExpression(block){
    switch(block.type){
      case 'webeeblocks_v2_elapsed':return{kind:'elapsed_time',unit:'s'};
      case 'webeeblocks_v2_range':{var direction=String(field(block,'DIRECTION'));if(SENSOR_DIRECTIONS.indexOf(direction)<0)fail('unsupported range direction: '+direction);return{kind:'range',direction:direction,unit:'m'};}
      case 'math_number':return{kind:'number',value:finite(field(block,'NUM'),'number')};
      case 'math_arithmetic':{
        var arithmetic=String(field(block,'OP'));
        if(ARITHMETIC_OPS.indexOf(arithmetic)<0)
          fail('unsupported arithmetic operation: '+arithmetic);
        return{kind:'arithmetic',op:arithmetic,left:valueChild(block,'A'),right:valueChild(block,'B')};
      }
      case 'variables_get':return{kind:'variable_get',variable:variableReference(block)};
      case 'logic_compare':{var compare=String(field(block,'OP'));if(['LT','LTE','GT','GTE','EQ','NEQ'].indexOf(compare)<0)fail('unsupported comparison: '+compare);return{kind:'compare',op:compare,left:valueChild(block,'A'),right:valueChild(block,'B')};}
      case 'logic_operation':{var logic=String(field(block,'OP'));if(logic!=='AND'&&logic!=='OR')fail('unsupported logic operation: '+logic);return{kind:'logic',op:logic,left:valueChild(block,'A'),right:valueChild(block,'B')};}
      default:fail('unsupported expression block: '+block.type);
    }
  }

  function repeatCount(block){
    // controls_repeat_ext has a value socket, not a TIMES field. Missing
    // input must not be coerced from null to zero or hide a broken schema.
    var expression=valueChild(block,'TIMES');
    if(expression.kind!=='number'||Math.floor(expression.value)!==expression.value)
      studentFail('repeat count must be an integer literal','Bloc « répéter » : utilisez un nombre entier de '+LIMITS.repeat.min+' à '+LIMITS.repeat.max+'.');
    return bounded(expression.value,'repeat',LIMITS.repeat);
  }

  function procedureName(name){
    if(typeof name!=='string'||!name.trim()||name.trim().length>80)
      studentFail('invalid procedure name','Donnez à chaque procédure un nom de 1 à 80 caractères.');
    return name.trim();
  }
  function procedureKey(name){return procedureName(name).toLowerCase();}
  function procedureBody(block,procedures){
    if(!procedures)fail('procedure call requires a workspace');
    var name=procedureName(block.getProcedureCall()),key=procedureKey(name);
    if(block.arguments_&&block.arguments_.length)
      studentFail('procedure parameters unsupported','Utilisez une procédure sans paramètre.');
    if(!procedures.definitions.has(key))
      studentFail('undefined procedure: '+name,'Définissez la procédure appelée avant de lancer.');
    if(procedures.stack.indexOf(key)>=0)
      studentFail('recursive procedure cycle: '+name,'Une procédure ne peut pas se rappeler, même par une autre procédure.');
    procedures.stack.push(key);
    try{return statementChildren(procedures.definitions.get(key),'STACK',procedures);}
    finally{procedures.stack.pop();}
  }
  function compileStatement(block,procedures){
    switch(block.type){
      case 'webeeblocks_takeoff':return{kind:'takeoff',height_m:1.0};
      case 'webeeblocks_forward':return{kind:'move',direction:'forward',distance_m:bounded(field(block,'DISTANCE'),'distance_m',LIMITS.distance_m)};
      case 'webeeblocks_turn':{var legacyAngle=bounded(field(block,'ANGLE'),'angle_deg',{min:-179,max:179});if(legacyAngle===0)studentFail('turn angle must be non-zero','Bloc « tourner » : choisissez un angle différent de zéro.');return{kind:'turn',angle_deg:legacyAngle};}
      case 'webeeblocks_land':return{kind:'land'};
      case 'webeeblocks_v2_land':return{kind:'land'};
      case 'webeeblocks_v2_takeoff':return{kind:'takeoff',height_m:motionArgument(block,'HEIGHT',LIMITS.height_m)};
      case 'webeeblocks_v2_move':{
        var exprDirection=String(field(block,'DIRECTION'));
        if(['forward','back','left','right'].indexOf(exprDirection)<0)fail('unsupported move direction: '+exprDirection);
        return{kind:'move',direction:exprDirection,distance_m:motionArgument(block,'DISTANCE',LIMITS.distance_m)};
      }
      case 'webeeblocks_v2_vertical':{
        var exprVertical=String(field(block,'DIRECTION'));
        if(exprVertical!=='up'&&exprVertical!=='down')fail('unsupported vertical direction: '+exprVertical);
        return{kind:'vertical',direction:exprVertical,distance_m:motionArgument(block,'DISTANCE',LIMITS.vertical_m)};
      }
      case 'webeeblocks_v2_turn':{
        var turnDirection=String(field(block,'DIRECTION'));
        var degrees=bounded(field(block,'ANGLE'),'angle_deg',{min:1,max:179});
        if(turnDirection!=='left'&&turnDirection!=='right')
          fail('unsupported turn direction: '+turnDirection);
        return{kind:'turn',angle_deg:turnDirection==='left'?degrees:-degrees};
      }
      case 'webeeblocks_v2_wait':return{kind:'wait',seconds:bounded(field(block,'SECONDS'),'wait_s',LIMITS.wait_s)};
      case 'webeeblocks_v2_speed':return{kind:'set_speed',speed_m_s:bounded(field(block,'SPEED'),'speed_m_s',LIMITS.speed_m_s)};
      case 'webeeblocks_v2_light':{var color=String(field(block,'COLOR'));if(LIGHT_COLORS.indexOf(color)<0)fail('unsupported light color: '+color);return{kind:'set_light',color:color};}
      case 'variables_set':return{kind:'set_variable',variable:variableReference(block),value:valueChild(block,'VALUE')};
      case 'math_change':{var changedVariable=variableReference(block);return{kind:'set_variable',variable:changedVariable,value:{kind:'arithmetic',op:'ADD',left:{kind:'variable_get',variable:changedVariable},right:valueChild(block,'DELTA')}};}
      case 'webeeblocks_v2_until':return{kind:'while',mode:'UNTIL',condition:valueChild(block,'BOOL'),body:statementChildren(block,'DO',procedures),max_iterations:25};
      case 'procedures_callnoreturn':return{kind:'call',name:procedureName(block.getProcedureCall()),body:procedureBody(block,procedures)};
      case 'controls_whileUntil':{
        var mode=String(field(block,'MODE'));
        if(mode!=='WHILE'&&mode!=='UNTIL')fail('unsupported loop mode');
        var rawLimit=field(block,'MAX_ITERATIONS');
        var max=rawLimit==null||rawLimit===''?100:finite(rawLimit,'max_iterations');
        if(Math.floor(max)!==max||max<1||max>100)
          studentFail('invalid conditional loop limit','La limite de boucle doit être un entier de 1 à 100.');
        return{kind:'while',mode:mode,condition:valueChild(block,'BOOL'),
          body:statementChildren(block,'DO',procedures),max_iterations:max};
      }
      case 'controls_repeat_ext':return{kind:'repeat',count:repeatCount(block),body:statementChildren(block,'DO',procedures)};
      case 'controls_if':{
        var result={kind:'if',condition:valueChild(block,'IF0'),
          then:statementChildren(block,'DO0',procedures)};
        var tail=result;
        // Lower Blockly's ordered IF1/DO1... mutator arms to ordinary AST v1 if/else.
        for(var arm=1;arm<=(block.elseifCount_||0);arm++){
          var next={kind:'if',condition:valueChild(block,'IF'+arm),
            then:statementChildren(block,'DO'+arm,procedures)};
          tail.else=[next];
          tail=next;
        }
        if(block.getInputTargetBlock('ELSE'))
          tail.else=statementChildren(block,'ELSE',procedures);
        return result;
      }
      default:fail('unsupported statement block: '+block.type);
    }
  }

  function compileSequence(first,procedures){
    if(procedures&&++procedures.depth>20)studentFail('procedure expansion nesting too deep','Le programme contient trop de blocs imbriqués. Simplifiez les boucles, conditions ou appels de procédures.');
    try{
      var result=[],block=first,guard=0;
      while(block){
        guard+=1;if(guard>200)studentFail('program too large','Une suite contient plus de 200 blocs. Utilisez une boucle ou simplifiez le programme.');
        if(procedures&&++procedures.nodes>2000)studentFail('procedure expansion too large','Le programme est trop volumineux une fois les procédures développées. Réduisez les appels ou simplifiez les procédures.');
        result.push(compileStatement(block,procedures));
        block=typeof block.getNextBlock==='function'?block.getNextBlock():null;
      }
      return result;
    }finally{if(procedures)procedures.depth-=1;}
  }

  function rejectNestedFlightBoundaries(sequence){
    (sequence||[]).forEach(function(statement){
      if(statement.kind==='takeoff'||statement.kind==='land')
        studentFail('takeoff and land are only allowed at top-level boundaries','Placez « décoller » au début et « atterrir » à la fin du programme principal, hors des boucles, conditions et procédures.');
      if(statement.kind==='repeat'||statement.kind==='while'||statement.kind==='call')
        rejectNestedFlightBoundaries(statement.body);
      if(statement.kind==='if'){
        rejectNestedFlightBoundaries(statement.then);
        rejectNestedFlightBoundaries(statement.else);
      }
    });
  }
  function validateFlightBoundaries(program){
    var takeoffIndex=program.findIndex(function(s){return s.kind!=='set_variable';});
    if(program.length<2||takeoffIndex<0||program[takeoffIndex].kind!=='takeoff'||program[program.length-1].kind!=='land')
      studentFail('program must start with takeoff and end with land','Après les initialisations, le programme doit commencer par « décoller » et se terminer par « atterrir ».',true);
    for(var i=0;i<program.length;i++){
      var statement=program[i];
      if(statement.kind==='takeoff'&&i!==takeoffIndex)studentFail('takeoff is only allowed after initial assignments','Utilisez un seul bloc « décoller », au début du programme après les initialisations.');
      if(statement.kind==='land'&&i!==program.length-1)studentFail('land is only allowed as the final top-level statement','Utilisez un seul bloc « atterrir », à la fin du programme principal.');
      if(statement.kind==='repeat'||statement.kind==='while'||statement.kind==='call')rejectNestedFlightBoundaries(statement.body);
      if(statement.kind==='if'){rejectNestedFlightBoundaries(statement.then);rejectNestedFlightBoundaries(statement.else);}
    }
  }

  function compileWorkspace(workspace){
    if(!workspace||typeof workspace.getTopBlocks!=='function')fail('invalid Blockly workspace');
    var allTops=workspace.getTopBlocks(true),procedures={definitions:new Map(),stack:[],nodes:0,depth:0};
    var tops=allTops.filter(function(block){
      if(block.type!=='procedures_defnoreturn')return true;
      var signature=block.getProcedureDef(),key=procedureKey(signature[0]);
      if(signature[1].length||signature[2])studentFail('procedure parameters unsupported','Utilisez une procédure sans paramètre ni résultat.');
      if(procedures.definitions.has(key))studentFail('duplicate procedure: '+signature[0],'Donnez des noms différents aux procédures.');
      procedures.definitions.set(key,block);return false;
    });
    if(tops.length===0)studentFail('Crazyflie program must have exactly one top-level sequence','Construisez un programme relié avant de lancer.',true);
    if(tops.length!==1)studentFail('Crazyflie program must have exactly one top-level sequence','Des blocs sont détachés du programme principal. Reliez-les ou supprimez-les avant de lancer.',true);
    // Check even unused definitions: invalid calls/cycles must not hide outside main.
    procedures.definitions.forEach(function(block,key){
      procedures.stack.push(key);
      try{rejectNestedFlightBoundaries(statementChildren(block,'STACK',procedures));}
      finally{procedures.stack.pop();}
    });
    var program=compileSequence(tops[0],procedures);validateFlightBoundaries(program);return{version:1,semantics:'webeeblocks-ast-v1',program:program};
  }


  function installConditionalLoopBounds(Blockly){
    var definition=Blockly&&Blockly.Blocks&&Blockly.Blocks.controls_whileUntil;
    if(!definition||definition.webeeblocksBoundedLoop||typeof definition.init!=='function'||typeof Blockly.FieldNumber!=='function')return;
    var original=definition.init;
    definition.init=function(){
      original.call(this);
      this.appendDummyInput('WEBEEBLOCKS_LOOP_BOUND').appendField('limite :')
        .appendField(new Blockly.FieldNumber(100,1,100,1),'MAX_ITERATIONS').appendField('itérations');
    };
    definition.webeeblocksBoundedLoop=true;
  }
  if(typeof Blockly!=='undefined')installConditionalLoopBounds(Blockly);

  return{
    installConditionalLoopBounds:installConditionalLoopBounds,LIMITS:LIMITS,
    SENSOR_DIRECTIONS:SENSOR_DIRECTIONS,LIGHT_COLORS:LIGHT_COLORS,
    ARITHMETIC_OPS:ARITHMETIC_OPS,compileExpression:compileExpression,
    compileStatement:compileStatement,compileSequence:compileSequence,
    compileWorkspace:compileWorkspace,validateFlightBoundaries:validateFlightBoundaries
  };
});
