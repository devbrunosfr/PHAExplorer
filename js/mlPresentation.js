const NOT_AVAILABLE = 'não disponível';
const WARNING = 'Classifica padrões do rótulo PHA; não é previsão de colisão ou de danos.';

function display(value) {
  if (value === undefined || value === null || value === '') return NOT_AVAILABLE;
  return String(value);
}

function officialLabel(object) {
  if (typeof object?.phaOfficial !== 'boolean') return NOT_AVAILABLE;
  return object.phaOfficial ? 'PHA (oficial NASA/JPL)' : 'não PHA (oficial NASA/JPL)';
}

function sourceLabel(source) {
  if (!source || typeof source !== 'object') return NOT_AVAILABLE;
  const bits = [];
  if (typeof source.provider === 'string' && source.provider) bits.push(source.provider);
  if (typeof source.url === 'string' && source.url) bits.push(source.url);
  return bits.length ? bits.join(' — ') : NOT_AVAILABLE;
}

function titleFor(status, object) {
  if (object?.dataType === 'simulated' || status === 'simulated') return 'Dado simulado — sem classificação';
  switch (status) {
    case 'offline': return 'Classificação ML offline';
    case 'loading': return 'Consultando classificação ML';
    case 'ineligible': return 'Objeto inelegível para classificação ML';
    case 'timeout': return 'Tempo limite da classificação ML excedido';
    case 'rate_limited': return 'Limite de consultas ML atingido';
    case 'success': return 'Saída de classificação orbital assistida por ML';
    case 'cancelled': return 'Consulta ML cancelada';
    default: return 'Erro na classificação ML';
  }
}

function messageFor(status, result, object, prediction, official) {
  if (object?.dataType === 'simulated' || status === 'simulated') {
    return 'Este objeto é demonstrativo; nenhuma inferência foi executada e dados simulados não são apresentados como observações reais.';
  }
  if (status === 'offline') return result?.reason || 'Serviço ML indisponível; os dados orbitais permanecem visíveis sem uma inferência.';
  if (status === 'loading') return 'A classificação está sendo solicitada ao serviço ML.';
  if (status === 'ineligible') return result?.reason || 'Os metadados, unidades ou elementos orbitais não atendem ao contrato ML.';
  if (status === 'timeout') return result?.reason || 'O serviço não respondeu dentro do limite de tempo; nenhuma classificação foi inventada.';
  if (status === 'rate_limited') return result?.reason || 'O serviço limitou temporariamente as consultas. Tente novamente mais tarde.';
  if (status === 'cancelled') return result?.reason || 'A consulta foi cancelada.';
  if (status !== 'success') return result?.reason || 'A classificação ML não pôde ser obtida.';
  if (object?.phaOfficial === true && prediction === 0) {
    return 'A designação oficial NASA/JPL é PHA.';
  }
  if (object?.phaOfficial === false && prediction === 1) {
    return 'O modelo retornou “PHA”, enquanto o campo oficial NASA/JPL indica “não PHA”. A predição não altera a designação oficial.';
  }
  if (official !== NOT_AVAILABLE) return 'A predição do modelo é separada do rótulo PHA oficial NASA/JPL.';
  return 'Resultado de classificação do rótulo PHA; não representa probabilidade de impacto.';
}

/** Convert a service result and object metadata into plain display text; this function creates no DOM. */
export function getMLPresentation(result, object) {
  const status = result?.status || 'loading';
  const data = result?.data && typeof result.data === 'object' ? result.data : {};
  const prediction = data.prediction === 0 || data.prediction === 1 ? data.prediction : null;
  const predLabel = prediction === null ? NOT_AVAILABLE : (prediction === 1 ? 'PHA' : 'não PHA');
  const official = officialLabel(object);
  const score = typeof data.score === 'number' && Number.isFinite(data.score)
    ? data.score.toFixed(4)
    : NOT_AVAILABLE;
  const rows = [
    ['Predição ML (rótulo PHA)', predLabel],
    ['PHA oficial NASA/JPL', official],
    ['Score de decisão', score],
    ['Modelo', display(data.model_name)],
    ['Versão do modelo', display(data.model_version)],
    ['Timestamp da inferência', display(data.inference_timestamp)],
    ['Limiar do modelo', typeof data.threshold === 'number' && Number.isFinite(data.threshold) ? String(data.threshold) : NOT_AVAILABLE],
    ['Fonte dos dados', sourceLabel(object?.source)],
    ['Dados consultados em', display(object?.source?.retrievedAt)],
  ];
  if (data.scope !== null && data.scope !== undefined) rows.push(['Escopo', String(data.scope)]);

  const tone = status === 'success' ? 'informative'
    : ['offline', 'timeout', 'rate_limited', 'error', 'network_error', 'server_error', 'model_unavailable', 'invalid_request', 'bad_response'].includes(status) ? 'warning'
      : 'neutral';

  return {
    title: titleFor(status, object),
    message: messageFor(status, result, object, prediction, official),
    tone,
    rows,
    warning: WARNING,
  };
}
